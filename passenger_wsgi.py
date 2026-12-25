import os, sys, time, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
TRACE = os.path.join(BASE, 'request_trace.txt')
TRACE_ENABLED = os.getenv('DJANGO_WSGI_TRACE', '0').strip().lower() in ('1', 'true', 'yes')


def log(msg, *, force=False):
    if not force and not TRACE_ENABLED:
        return
    try:
        with open(TRACE, 'a') as f:
            f.write(time.strftime('%H:%M:%S ') + msg + '\n')
    except Exception:
        pass


log('--- process start ---')
_app = None
try:
    from django.core.wsgi import get_wsgi_application
    from django.core.signals import got_request_exception

    if TRACE_ENABLED:
        def _on_exc(sender, request=None, **kw):
            log('EXCEPTION:\n' + traceback.format_exc(), force=True)

        got_request_exception.connect(_on_exc)
    _app = get_wsgi_application()
    log('django loaded')
except Exception:
    log('STARTUP FAILED:\n' + traceback.format_exc(), force=True)


def application(environ, start_response):
    if _app is None:
        start_response('500 Internal Server Error', [('Content-Type', 'text/plain')])
        return [b'startup failed - see request_trace.txt']

    if not TRACE_ENABLED:
        return _app(environ, start_response)

    log('request ' + environ.get('REQUEST_METHOD', '') + ' ' + environ.get('PATH_INFO', ''))

    def sr(status, headers, exc_info=None):
        log('  response ' + status)
        return start_response(status, headers, exc_info)

    try:
        return _app(environ, sr)
    except Exception:
        log('UNCAUGHT:\n' + traceback.format_exc(), force=True)
        raise