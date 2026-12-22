"""Bounded local BLS 4.0 workbook reader; no network access or inferred values."""
from dataclasses import dataclass
from decimal import Decimal,InvalidOperation
import hashlib
from pathlib import Path
import zipfile
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from openpyxl.xml import DEFUSEDXML


BLS_VERSION='4.0'
BLS_RELEASE='2025-DE'
ATTRIBUTION='Max Rubner-Institut (2025): Bundeslebensmittelschlüssel (BLS), Version 4.0 — Deutsche Nährstoffdatenbank. Karlsruhe. DOI: 10.25826/Data20251217-134202-0'
LICENSE_URL='https://creativecommons.org/licenses/by/4.0/'
SOURCE_URL='https://blsdb.de/download'
MAPPING={
    'kcal':('ENERCC','ENERCC Energie (Kilokalorien) [kcal/100g]','kcal'),
    'protein_g':('PROT625','PROT625 Protein (Nx6,25) [g/100g]','g'),
    'fibre_g':('FIBT','FIBT Ballaststoffe, gesamt [g/100g]','g'),
    'carbs_g':('CHO','CHO Kohlenhydrate, verfügbar [g/100g]','g'),
    'fat_g':('FAT','FAT Fett [g/100g]','g'),
}
QUALIFIERS={'<LOD','<LOD or <LOQ','-','TR','<LOQ'}
MODIFICATIONS='Five macro metrics selected; source qualifiers retained with null numeric values. No missing or trace value is replaced by zero.'


class BLSFailure(ValueError):
    def __init__(self,code):
        super().__init__(code)
        self.code=code


@dataclass(frozen=True)
class Food:
    code:str
    name_de:str
    name_en:str
    values:dict[str,Decimal|None]
    provenance:dict[str,dict]


@dataclass(frozen=True)
class Dataset:
    digest:str
    components_digest:str
    foods:list[Food]


def _preflight(path):
    source=Path(path)
    if source.stat().st_size>100*1024*1024:raise BLSFailure('BLS_IMPORT_LIMIT')
    try:
        with zipfile.ZipFile(source) as archive:
            entries=archive.infolist()
            if len(entries)>5000 or sum(entry.file_size for entry in entries)>512*1024*1024:
                raise BLSFailure('BLS_IMPORT_LIMIT')
            if any(entry.flag_bits&1 for entry in entries):raise BLSFailure('BLS_INVALID_WORKBOOK')
    except (OSError,zipfile.BadZipFile):raise BLSFailure('BLS_INVALID_WORKBOOK') from None
    if not DEFUSEDXML:raise BLSFailure('BLS_XML_PROTECTION_REQUIRED')
    with source.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def _text(value):
    if not isinstance(value,str) or not value.strip():raise BLSFailure('BLS_INVALID_CELL')
    return value


def _value(value):
    if value is None:return None,None
    if isinstance(value,bool):raise BLSFailure('BLS_INVALID_CELL')
    if isinstance(value,str) and value in QUALIFIERS:return None,value
    if not isinstance(value,(str,int,float,Decimal)):raise BLSFailure('BLS_INVALID_CELL')
    try:
        number=Decimal(str(value).replace(',','.'))
    except InvalidOperation:raise BLSFailure('BLS_INVALID_CELL') from None
    if not number.is_finite() or not 0<=number<Decimal('10000000000'):
        raise BLSFailure('INVALID_NUTRIENT')
    # Nutrient concentrations retain up to eight places; portion quantities use four.
    if number.as_tuple().exponent < -8:
        raise BLSFailure('BLS_UNSUPPORTED_PRECISION')
    return number,None


def _read_bls(data_path,components_path,version=BLS_VERSION)->Dataset:
    if version!=BLS_VERSION:raise BLSFailure('BLS_UNSUPPORTED_VERSION')
    digest=_preflight(data_path);component_digest=_preflight(components_path)
    references=load_workbook(components_path,read_only=True,data_only=True,keep_links=False)
    try:
        if references.sheetnames!=['BLS_4_0']:raise BLSFailure('BLS_SCHEMA_MISMATCH')
        rows=references.active.iter_rows(values_only=True)
        header=next(rows,())
        expected=('Index','Nährstoffcode / Component code','Nährstoffbezeichnung','Component name','Einheit / Unit')
        if tuple(header[:5])!=expected:raise BLSFailure('BLS_SCHEMA_MISMATCH')
        units={}
        for index,row in enumerate(rows,1):
            if index>1000:raise BLSFailure('BLS_IMPORT_LIMIT')
            if len(row)>4 and row[1] in {item[0] for item in MAPPING.values()}:
                if row[1] in units:raise BLSFailure('BLS_SCHEMA_MISMATCH')
                units[row[1]]=row[4]
        if any(units.get(code)!=unit for code,_,unit in MAPPING.values()):raise BLSFailure('BLS_SCHEMA_MISMATCH')
    finally:references.close()
    workbook=load_workbook(data_path,read_only=True,data_only=True,keep_links=False)
    try:
        if workbook.sheetnames!=['BLS_4_0_Daten_2025_DE']:raise BLSFailure('BLS_SCHEMA_MISMATCH')
        rows=workbook.active.iter_rows(values_only=True)
        headers=tuple(next(rows,()))
        required=['BLS Code','Lebensmittelbezeichnung','Food name']
        for code,header,_ in MAPPING.values():required.extend([header,code+' Datenherkunft',code+' Referenz'])
        if any(headers.count(header)!=1 for header in required):raise BLSFailure('BLS_SCHEMA_MISMATCH')
        positions={header:headers.index(header) for header in required}
        foods=[];seen=set()
        for index,row in enumerate(rows,1):
            if index>25000:raise BLSFailure('BLS_IMPORT_LIMIT')
            if all(value is None for value in row):continue
            code=_text(row[positions['BLS Code']])
            if code in seen:raise BLSFailure('BLS_DUPLICATE_CODE')
            seen.add(code);values={};provenance={}
            for metric,(component,header,_) in MAPPING.items():
                value,qualifier=_value(row[positions[header]])
                values[metric]=value
                origin=row[positions[component+' Datenherkunft']]
                reference=row[positions[component+' Referenz']]
                provenance[metric]={'component':component,'qualifier':qualifier,'origin':str(origin) if origin is not None else None,'reference':str(reference) if reference is not None else None}
            foods.append(Food(code,_text(row[positions['Lebensmittelbezeichnung']]),_text(row[positions['Food name']]),values,provenance))
        if not foods:raise BLSFailure('BLS_EMPTY_DATASET')
        return Dataset(digest,component_digest,foods)
    except (IndexError,TypeError):raise BLSFailure('BLS_INVALID_WORKBOOK') from None
    finally:workbook.close()


def read_bls(data_path,components_path,version=BLS_VERSION)->Dataset:
    try:
        return _read_bls(data_path,components_path,version)
    except BLSFailure:
        raise
    except (OSError,ValueError,TypeError,KeyError,EOFError,zipfile.BadZipFile,InvalidFileException,DefusedXmlException,ParseError):
        raise BLSFailure('BLS_INVALID_WORKBOOK') from None
