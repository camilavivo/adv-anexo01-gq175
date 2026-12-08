"""Stateless MCP HTTP adapter. No customer data is available to discovery."""
import json, os, secrets, logging
from functools import lru_cache
from urllib.parse import urlsplit
import jwt
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError
from app.models import Payload

router = APIRouter()
VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')
TOOL = 'gerar_docx_rotulagem'
SCOPE = 'rotulagem.generate'
log = logging.getLogger(__name__)


def base():
    return os.getenv('ROTULAGEM_BASE_URL', 'https://adv-anexo01-gq175.onrender.com').rstrip('/')


def oauth_config():
    names = ('ROTULAGEM_OAUTH_ISSUER', 'ROTULAGEM_OAUTH_JWKS_URL', 'ROTULAGEM_OAUTH_AUDIENCE')
    issuer, jwks, audience = (os.getenv(n, '').strip() for n in names)
    if not all((issuer, jwks, audience)) or any(urlsplit(x).scheme != 'https' or not urlsplit(x).netloc for x in (issuer, jwks)):
        return None
    return issuer, jwks, audience


@lru_cache(maxsize=4)
def jwk_client(url):
    return jwt.PyJWKClient(url, timeout=5)


def permitted(request):
    h = request.headers.get('authorization', '')
    if not h.startswith('Bearer '):
        return False
    token = h[7:]
    key = os.getenv('ROTULAGEM_API_KEY', '')
    if key and secrets.compare_digest(token, key):
        return True
    config = oauth_config()
    if not config:
        return False
    issuer, jwks, audience = config
    try:
        signing = jwk_client(jwks).get_signing_key_from_jwt(token)
        claims = jwt.decode(token, signing.key, algorithms=['RS256'], audience=audience, issuer=issuer, options={'require': ['exp', 'iss', 'aud', 'sub']})
        return SCOPE in str(claims.get('scope', claims.get('scp', ''))).split()
    except (jwt.PyJWTError, ValueError, OSError):
        return False


@router.get('/.well-known/oauth-protected-resource/mcp')
@router.get('/.well-known/oauth-protected-resource')
def metadata():
    config = oauth_config()
    if not config:
        raise HTTPException(404, 'OAuth ainda nao configurado')
    return {'resource': base()+'/mcp', 'authorization_servers': [config[0]], 'scopes_supported': [SCOPE], 'bearer_methods_supported': ['header']}


def result(rid, value):
    return {'jsonrpc': '2.0', 'id': rid, 'result': value}


def err(rid, code, message):
    return {'jsonrpc': '2.0', 'id': rid, 'error': {'code': code, 'message': message}}


def tool_error(rid, message, challenge=False):
    data = {'content': [{'type': 'text', 'text': message}], 'isError': True}
    if challenge and oauth_config():
        data['_meta'] = {'mcp/www_authenticate': ['Bearer resource_metadata="'+base()+'/.well-known/oauth-protected-resource/mcp", scope="'+SCOPE+'"']}
    return result(rid, data)


def spec():
    security = [{'type': 'oauth2', 'scopes': [SCOPE]}]
    return {'name': TOOL, 'title': 'Gerar Anexo 01 GQ175 Rev.11', 'description': 'Gerar DOCX somente com as 22 e 6 linhas da versao final expressamente aprovada pelo usuario e sem pendencias criticas. Nao aprova arte.', 'inputSchema': Payload.model_json_schema(), 'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': False, 'openWorldHint': False}, 'securitySchemes': security, '_meta': {'securitySchemes': security}}


@router.post('/mcp')
async def mcp(request: Request):
    origin = request.headers.get('origin')
    allowed = set(filter(None, os.getenv('ROTULAGEM_MCP_ALLOWED_ORIGINS', '').split(',')))
    if origin and origin not in allowed:
        return Response(status_code=403)
    if request.headers.get('mcp-protocol-version', VERSIONS[1]) not in VERSIONS:
        return Response(status_code=400)
    raw = await request.body()
    if len(raw) > 1000000:
        return Response(status_code=413)
    try:
        msg = json.loads(raw)
    except (ValueError, UnicodeError):
        return JSONResponse(err(None, -32700, 'Parse error'), status_code=400)
    if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
        return JSONResponse(err(None, -32600, 'Invalid request'), status_code=400)
    rid, method = msg.get('id'), msg['method']
    params = msg.get('params', {})
    if 'id' not in msg:
        return Response(status_code=202)
    if not isinstance(params, dict):
        return err(rid, -32602, 'Invalid params')
    if method == 'initialize':
        version = params.get('protocolVersion')
        return result(rid, {'protocolVersion': version if version in VERSIONS else VERSIONS[0], 'capabilities': {'tools': {'listChanged': False}}, 'serverInfo': {'name': 'adv-rotulagem', 'version': '1.1.0'}})
    if method == 'ping':
        return result(rid, {})
    if method == 'tools/list':
        return result(rid, {'tools': [spec()]})
    if method != 'tools/call':
        return err(rid, -32601, 'Method not found')
    if params.get('name') != TOOL:
        return err(rid, -32602, 'Unknown tool')
    if not permitted(request):
        return tool_error(rid, 'Autenticacao obrigatoria. Nenhum documento gerado.', challenge=True)
    try:
        p = Payload.model_validate(params.get('arguments', {}))
        from app.main import url
        value = url(p, request)
    except (ValidationError, HTTPException, ValueError):
        return tool_error(rid, 'Geracao bloqueada: confira aprovacao, pendencias criticas e as 28 linhas oficiais.')
    except Exception:
        log.error('Falha interna na geracao MCP')
        return tool_error(rid, 'Falha interna na geracao.')
    return result(rid, {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False)}], 'structuredContent': value})


@router.get('/mcp')
@router.delete('/mcp')
def unsupported_transport():
    return Response(status_code=405, headers={'Allow': 'POST'})
