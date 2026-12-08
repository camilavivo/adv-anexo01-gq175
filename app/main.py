"""API de rotulagem Rev.11; chave somente via ambiente."""
from fastapi import FastAPI, Depends, HTTPException, Header, Request
from fastapi.responses import Response
from pathlib import Path
from io import BytesIO
import base64, datetime, os, secrets, time, re, threading
from app.models import Payload
from app.fill_docx import fill_docx
app=FastAPI(title='ADVFARMA - Anexo 01 GQ175 Rev.11')
TEMPLATE=Path(__file__).resolve().parents[1]/'templates/ANEXO_01_GQ175_Rev11_BASE.docx'
TTL=600; MAX_DOWNLOADS=32; lock=threading.Lock(); downloads={}
def auth(authorization: str|None=Header(default=None)):
    key=os.getenv('ROTULAGEM_API_KEY')
    if not key: raise HTTPException(503,'Geracao nao configurada')
    if not secrets.compare_digest(authorization or '', 'Bearer '+key): raise HTTPException(401,'Nao autorizado')
def build(p):
    try:
        p.validar_liberacao()
        doc,report=fill_docx(str(TEMPLATE),[i.model_dump() for i in p.tabela3_simplificada],[i.model_dump() for i in p.tabela4_simplificada])
    except ValueError as e: raise HTTPException(422,str(e))
    buf=BytesIO();doc.save(buf)
    name=re.sub(r'[^a-zA-Z0-9_-]','_',p.nome_produto)[:100]
    return buf.getvalue(),f'ANEXO01_{name}_Rev11_{secrets.token_hex(8)}.docx',report
@app.get('/health')
def health(): return {'status':'ok','time':datetime.datetime.now(datetime.timezone.utc).isoformat()}
@app.get('/schema')
def schema(): return Payload.model_json_schema()
@app.post('/gerar-docx',dependencies=[Depends(auth)])
def binary(p:Payload):
    data,name,_=build(p);return Response(data,media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',headers={'Content-Disposition':f'attachment; filename="{name}"','Cache-Control':'no-store'})
@app.post('/gerar-docx-b64',dependencies=[Depends(auth)])
def b64(p:Payload):
    data,name,report=build(p);return {'filename':name,'file_b64':base64.b64encode(data).decode(),'report':report}
def purge():
    now=time.monotonic()
    for k in list(downloads):
        if downloads[k][0]<=now: del downloads[k]
@app.post('/gerar-docx-url',dependencies=[Depends(auth)])
def url(p:Payload,request:Request):
    data,name,report=build(p)
    token=secrets.token_urlsafe(32)
    with lock:
        purge()
        if len(downloads)>=MAX_DOWNLOADS: raise HTTPException(503,'Limite temporario atingido')
        downloads[token]=(time.monotonic()+TTL,data,name)
    base=os.getenv('ROTULAGEM_BASE_URL','https://adv-anexo01-gq175.onrender.com').rstrip('/')
    return {'filename':name,'url':f'{base}/downloads/{token}','report':report,'expires_in':TTL}
@app.get('/downloads/{token}')
def download(token:str):
    with lock:
        purge(); entry=downloads.pop(token,None)
    if entry is None: raise HTTPException(404,'Link invalido, expirado ou utilizado')
    _,data,name=entry
    return Response(data,media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',headers={'Content-Disposition':f'attachment; filename="{name}"','Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
@app.post('/save-b64',dependencies=[Depends(auth)])
def legacy():
    raise HTTPException(410,'Rota de gravacao arbitraria desativada; usar /gerar-docx-url')

from app.mcp_adapter import router as mcp_router
app.include_router(mcp_router)
