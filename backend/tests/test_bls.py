from decimal import Decimal
from pathlib import Path
import pytest
from openpyxl import Workbook
from app.modules.nutrition.bls import BLSFailure,MAPPING,read_bls


def workbooks(tmp_path,*,value='1.23456',unit='kcal',sheet='BLS_4_0_Daten_2025_DE',duplicate=False):
    references=Workbook();references.active.title='BLS_4_0'
    references.active.append(['Index','Nährstoffcode / Component code','Nährstoffbezeichnung','Component name','Einheit / Unit'])
    for index,(code,_,metric_unit) in enumerate(MAPPING.values()):references.active.append([index,code,'Synthetic component','Synthetic component',unit if code=='ENERCC' else metric_unit])
    component_path=tmp_path/'components.xlsx';references.save(component_path)
    workbook=Workbook();workbook.active.title=sheet
    header=['BLS Code','Lebensmittelbezeichnung','Food name'];row=['SYNTHETIC-1','Synthetische Testzutat','Synthetic test ingredient']
    for code,name,_ in MAPPING.values():header.extend([name,code+' Datenherkunft',code+' Referenz']);row.extend([value,'Synthetic source','Synthetic reference'])
    workbook.active.append(header);workbook.active.append(row)
    if duplicate:workbook.active.append(row)
    data_path=tmp_path/'data.xlsx';workbook.save(data_path)
    return data_path,component_path


def test_verified_component_codes_units_and_precision(tmp_path):
    paths=workbooks(tmp_path)
    result=read_bls(*paths)
    assert len(result.foods)==1
    assert result.foods[0].values['protein_g']==Decimal('1.23456')
    assert result.foods[0].values['carbs_g']==Decimal('1.23456')
    assert result.foods[0].provenance['kcal']['component']=='ENERCC'
    assert len(result.digest)==64


@pytest.mark.parametrize('qualifier',['<LOD','<LOD or <LOQ','-','TR','<LOQ'])
def test_qualifiers_remain_unknown_never_zero(tmp_path,qualifier):
    result=read_bls(*workbooks(tmp_path,value=qualifier))
    assert result.foods[0].values['protein_g'] is None
    assert result.foods[0].provenance['protein_g']['qualifier']==qualifier


@pytest.mark.parametrize('options,code',[({'unit':'kJ'},'BLS_SCHEMA_MISMATCH'),({'sheet':'BLS_3_02'},'BLS_SCHEMA_MISMATCH'),({'duplicate':True},'BLS_DUPLICATE_CODE'),({'value':'-1'},'INVALID_NUTRIENT'),({'value':'1.234567891'},'BLS_UNSUPPORTED_PRECISION'),({'value':'unknown arbitrary text'},'BLS_INVALID_CELL')])
def test_wrong_versions_units_and_invalid_values_fail(tmp_path,options,code):
    with pytest.raises(BLSFailure,match=code):read_bls(*workbooks(tmp_path,**options))
    with pytest.raises(BLSFailure,match='BLS_UNSUPPORTED_VERSION'):read_bls(*workbooks(tmp_path),version='3.02')


def test_invalid_files_and_xml_are_rejected_without_path_diagnostics(tmp_path):
    paths=workbooks(tmp_path)
    with pytest.raises(BLSFailure,match='BLS_INVALID_WORKBOOK') as failure:
        read_bls(tmp_path/'not-present.xlsx',paths[1])
    assert str(tmp_path) not in str(failure.value)
    import zipfile
    replacement=tmp_path/'malicious.xlsx'
    with zipfile.ZipFile(paths[1]) as source,zipfile.ZipFile(replacement,'w') as destination:
        for entry in source.infolist():
            value=source.read(entry.filename)
            if entry.filename=='xl/workbook.xml':
                value=b'<?xml version="1.0"?><!DOCTYPE workbook [<!ENTITY forbidden "never expand">]><workbook>&forbidden;</workbook>'
            destination.writestr(entry,value)
    with pytest.raises(BLSFailure,match='BLS_INVALID_WORKBOOK'):
        read_bls(paths[0],replacement)
