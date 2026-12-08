"""Exact bounded public-file retrieval with the same parser as local intake."""
import hashlib
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from .connectors import ConnectorError
from .free_geospatial_data import _bytes_request
from .research_files import MAX_BYTES, prepare_file, validate_filename


def fetch(source_id, params=None, credentials=None):
    params={} if params is None else params
    if source_id!='public_file' or not isinstance(params,dict) or credentials not in (None,{}):
        raise ConnectorError('Public files accept object parameters and no credentials; use masked provider setup for authenticated APIs')
    allowed={'url','filename','maximum_bytes','media_type','column_types','clock_columns','availability_policy','json_path'}
    if set(params)-allowed:raise ConnectorError('Unsupported public-file parameter')
    url=params.get('url')
    if not isinstance(url,str) or not 1<=len(url)<=4096 or any(ord(c)<33 or ord(c)>126 for c in url):
        raise ConnectorError('Supply a bounded public HTTPS file URL')
    try:
        parsed=urlsplit(url)
        if parsed.scheme!='https' or not parsed.hostname or parsed.port not in (None,443) or parsed.username or parsed.password or parsed.fragment:
            raise ValueError()
        query=parse_qsl(parsed.query,keep_blank_values=True,strict_parsing=True,max_num_fields=50)
    except (ValueError,UnicodeError):raise ConnectorError('Use a public HTTPS443 URL without user information, fragment or malformed query') from None
    secret_names={'apikey','api_key','api-key','key','token','access_token','signature','sig','subscription-key','authorization'}
    if any(name.casefold() in secret_names or name.casefold().startswith(('x-amz-','x-goog-')) for name,_ in query):
        raise ConnectorError('Do not put credentials or signed URLs into public-file parameters; use provider-specific masked setup or import the permitted file')
    maximum=params.get('maximum_bytes',8*1024*1024)
    if type(maximum) is not int or not 1<=maximum<=MAX_BYTES:
        raise ConnectorError('maximum_bytes must be 1 to 64 MiB')
    filename=params.get('filename',unquote(parsed.path.rsplit('/',1)[-1]))
    validate_filename(filename)
    data=_bytes_request(url,maximum=maximum,accept='application/octet-stream')
    fetched=prepare_file(data,filename=filename,media_type=params.get('media_type'),column_types=params.get('column_types'),
                         clock_columns=params.get('clock_columns'),availability_policy=params.get('availability_policy','unknown'),source_id='public_file',json_path=params.get('json_path'))
    fetched['request']={'url':url,'method':'GET','params':{key:value for key,value in params.items() if key!='url'}}
    fetched['provenance'].update(public_url=url,provider_origin_verified=True,source_identity_scope='Retrieved bytes from the declared URL; no independent accuracy, authorship or publication certification',
        redirect_policy='none',response_bytes=len(data),response_sha256=hashlib.sha256(data).hexdigest(),
        module_hashes={'public_files.py':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                       'research_files.py':hashlib.sha256(Path(__file__).with_name('research_files.py').read_bytes()).hexdigest(),
                       'free_geospatial_data.py':hashlib.sha256(Path(__file__).with_name('free_geospatial_data.py').read_bytes()).hexdigest()})
    fetched['warnings'][0]='Public file retrieved from its explicit URL. Source accuracy, units, revisions and permitted use remain source/user assertions.'
    fetched['warnings'].append('No redirect was followed. CSV/JSON table parsing does not certify historical publication; binary formats remain retained assets for explicit decoding/extraction.')
    return fetched
