from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.core.auth import MembershipContext, require_membership
from app.core.database import get_db
from app.core.errors import ErrorResponse, fail
from app.modules.imports.parser import ImportFailure
from app.modules.imports.schemas import ImportReport
from app.modules.imports.service import import_file

router = APIRouter(prefix='/api/v1/households/{household_id}', responses={code:{'model':ErrorResponse} for code in (401,403,404,413,415,422,503)})


@router.post('/imports', status_code=201, response_model=ImportReport, openapi_extra={
    'requestBody': {'required':True,'content':{'multipart/form-data':{'schema':{
        'type':'object','required':['file'],'properties':{'file':{'type':'string','format':'binary'}}}}}}
})
async def upload(request: Request, context: MembershipContext = Depends(require_membership),
                 db: Session = Depends(get_db, scope='function')):
    settings = request.app.state.settings
    if not request.headers.get('content-type','').lower().startswith('multipart/form-data'):
        fail(415,'UNSUPPORTED_IMPORT','Use a multipart Mela file upload.')
    # Membership is checked before invoking multipart parsing or consuming the body.
    maximum_body = settings.max_upload_bytes + 1024*1024
    exceeded = False
    async def bounded_stream():
        nonlocal exceeded
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > maximum_body:
                exceeded = True
                raise MultiPartException('Upload limit exceeded')
            yield chunk
    try:
        parser = MultiPartParser(request.headers, bounded_stream(), max_files=1, max_fields=0)
        form = await parser.parse()
    except MultiPartException:
        if exceeded:
            fail(413,'IMPORT_LIMIT','Import exceeds the configured limit.',params={'limit':'upload_bytes','maximum':settings.max_upload_bytes})
        fail(422,'INVALID_UPLOAD','Provide exactly one file field.')
    try:
        file = form.get('file')
        if len(form) != 1 or not isinstance(file,UploadFile) or not file.filename:
            fail(422,'INVALID_UPLOAD','Provide exactly one file field.')
        try:
            return await run_in_threadpool(import_file, db, settings, context.household.id,
                                           context.membership.user_id, file.file, file.filename, request.app.state.clock)
        except ImportFailure as error:
            fail(error.status,error.code,'Import rejected.',params=error.params)
    finally:
        await form.close()
