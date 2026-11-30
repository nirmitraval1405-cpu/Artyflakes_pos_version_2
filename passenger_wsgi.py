import os, sys, time, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
TRACE = os.path.join(BASE, 'request_trace.txt')


def log(msg):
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

    def _on_exc(sender, request=None, **kw):
        log('EXCEPTION:\n' + traceback.format_exc())

    got_request_exception.connect(_on_exc)
    _app = get_wsgi_application()
    log('django loaded')
except Exception:
    log('STARTUP FAILED:\n' + traceback.format_exc())


def application(environ, start_response):
    log('request ' + environ.get('REQUEST_METHOD', '') + ' ' + environ.get('PATH_INFO', ''))
    if _app is None:
        start_response('500 Internal Server Error', [('Content-Type', 'text/plain')])
        return [b'startup failed - see request_trace.txt']

    def sr(status, headers, exc_info=None):
        log('  response ' + status)
        return start_response(status, headers, exc_info)

    try:
        return _app(environ, sr)
    except Exception:
        log('UNCAUGHT:\n' + traceback.format_exc())
        raise