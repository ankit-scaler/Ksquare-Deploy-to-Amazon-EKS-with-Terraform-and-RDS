
import json
import logging
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    stream=sys.stdout
)

logger = logging.getLogger('devops-task-board')

ROOT = Path(__file__).resolve().parent

DB_CONFIG = {
    'host': os.environ.get('DB_HOST', 'localhost'),
    'port': os.environ.get('DB_PORT', '5432'),
    'dbname': os.environ.get('DB_NAME', 'taskboard'),
    'user': os.environ.get('DB_USER', 'postgres'),
    'password': os.environ.get('DB_PASSWORD', ''),
    'sslmode': os.environ.get('DB_SSLMODE', 'require'),
    'connect_timeout': 2,
    'options': '-c statement_timeout=3000',
}

SEED_TASKS = [
    ('Build Docker image', True),
    ('Deploy application to Kubernetes', False),
    ('Configure Prometheus monitoring', False),
]

# Any constant works; it only has to be the same in every Pod.
SCHEMA_LOCK_ID = 727001
MAX_ID = 2**63 - 1

schema_ready = threading.Event()


def log_db_error(action, error):
    text = str(error)
    if DB_CONFIG['password']:
        text = text.replace(DB_CONFIG['password'], '***')
    logger.error('Database error during %s: %s: %s',
                 action, type(error).__name__, text.strip())


def connect():
    return psycopg.connect(row_factory=dict_row, **DB_CONFIG)


def init_schema():
    # One transaction. The advisory lock stops several Pods from creating
    # the table at once, and seed rows are added only when it is new.
    with connect() as conn:
        conn.execute('SELECT pg_advisory_xact_lock(%s)', (SCHEMA_LOCK_ID,))
        row = conn.execute(
            "SELECT to_regclass('public.tasks') IS NULL AS missing"
        ).fetchone()

        if not row['missing']:
            return

        conn.execute(
            'CREATE TABLE IF NOT EXISTS public.tasks ('
            ' id BIGSERIAL PRIMARY KEY,'
            ' title VARCHAR(120) NOT NULL,'
            ' done BOOLEAN NOT NULL DEFAULT FALSE)'
        )

        for title, done in SEED_TASKS:
            conn.execute(
                'INSERT INTO public.tasks (title, done) VALUES (%s, %s)',
                (title, done)
            )


def init_schema_with_retry(delay=5):
    while True:
        try:
            init_schema()
            schema_ready.set()
            logger.info('Database schema is ready')
            return
        except psycopg.Error as error:
            log_db_error('startup', error)
            time.sleep(delay)


def query(sql, params=()):
    with connect() as conn:
        return conn.execute(sql, params).fetchall()


class Handler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        logger.info('%s %s', self.address_string(), fmt % args)

    def send_bytes(
        self,
        code,
        body,
        content_type='application/json; charset=utf-8'
    ):
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def respond(self, code, obj):
        self.send_bytes(code, json.dumps(obj).encode('utf-8'))

    def run_query(self, sql, params=()):
        """Return rows, or None after sending an error response."""
        try:
            return query(sql, params)
        except psycopg.DataError:
            self.respond(400, {'error': 'Invalid input'})
        except psycopg.Error as error:
            log_db_error('request', error)
            self.respond(503, {'error': 'Database unavailable'})
        return None

    def database_ready(self):
        if not schema_ready.is_set():
            return False
        try:
            query('SELECT 1 FROM public.tasks LIMIT 1')
            return True
        except psycopg.Error as error:
            log_db_error('readiness check', error)
            return False

    def read_json(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))

            if not 0 < size <= 4096:
                return None

            obj = json.loads(self.rfile.read(size))

            return obj if isinstance(obj, dict) else None

        except (ValueError, json.JSONDecodeError):
            return None

    def do_GET(self):
        path = urlparse(self.path).path

        if path == '/readyz' and not self.database_ready():
            return self.respond(503, {'status': 'not ready'})

        if path in ('/healthcheck', '/readyz'):
            return self.respond(
                200,
                {
                    'status': (
                        'healthy'
                        if path == '/healthcheck'
                        else 'ready'
                    ),
                    'timestamp': datetime.now(
                        timezone.utc
                    ).isoformat()
                }
            )

        if path == '/api/tasks':
            tasks = self.run_query(
                'SELECT id, title, done FROM public.tasks ORDER BY id'
            )

            if tasks is None:
                return

            return self.respond(200, {'tasks': tasks})

        files = {
            '/': (
                'index.html',
                'text/html; charset=utf-8'
            ),
            '/static/styles.css': (
                'static/styles.css',
                'text/css; charset=utf-8'
            ),
            '/static/app.js': (
                'static/app.js',
                'application/javascript; charset=utf-8'
            ),
            '/static/images/logo.svg': (
                'static/images/logo.svg',
                'image/svg+xml'
            ),
            '/static/images/empty-state.svg': (
                'static/images/empty-state.svg',
                'image/svg+xml'
            )
        }

        if path not in files:
            return self.respond(404, {'error': 'Not found'})

        filename, content_type = files[path]

        return self.send_bytes(
            200,
            (ROOT / filename).read_bytes(),
            content_type
        )

    def do_POST(self):
        if urlparse(self.path).path != '/api/tasks':
            return self.respond(404, {'error': 'Not found'})

        obj = self.read_json()
        title = obj.get('title') if obj else None

        if (
            not isinstance(title, str)
            or not title.strip()
            or len(title.strip()) > 120
        ):
            return self.respond(
                400,
                {'error': 'Title must contain 1–120 characters'}
            )

        rows = self.run_query(
            'INSERT INTO public.tasks (title) VALUES (%s) '
            'RETURNING id, title, done',
            (title.strip(),)
        )

        if rows is None:
            return

        task = rows[0]

        logger.info('Created task id=%s', task['id'])

        return self.respond(201, task)

    def do_PATCH(self):
        path = urlparse(self.path).path

        if not path.startswith('/api/tasks/'):
            return self.respond(404, {'error': 'Not found'})

        try:
            task_id = int(path.rsplit('/', 1)[-1])
        except ValueError:
            return self.respond(404, {'error': 'Not found'})

        obj = self.read_json()

        if not obj or not isinstance(obj.get('done'), bool):
            return self.respond(
                400,
                {'error': 'done must be boolean'}
            )

        if not 0 < task_id <= MAX_ID:
            return self.respond(404, {'error': 'Task not found'})

        rows = self.run_query(
            'UPDATE public.tasks SET done = %s WHERE id = %s '
            'RETURNING id, title, done',
            (obj['done'], task_id)
        )

        if rows is None:
            return

        if not rows:
            return self.respond(404, {'error': 'Task not found'})

        return self.respond(200, rows[0])

    def do_DELETE(self):
        path = urlparse(self.path).path

        if not path.startswith('/api/tasks/'):
            return self.respond(404, {'error': 'Not found'})

        try:
            task_id = int(path.rsplit('/', 1)[-1])
        except ValueError:
            return self.respond(404, {'error': 'Not found'})

        if not 0 < task_id <= MAX_ID:
            return self.respond(404, {'error': 'Task not found'})

        rows = self.run_query(
            'DELETE FROM public.tasks WHERE id = %s RETURNING id',
            (task_id,)
        )

        if rows is None:
            return

        if not rows:
            return self.respond(404, {'error': 'Task not found'})

        return self.respond(200, {'deleted': task_id})


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '8080'))

    server = ThreadingHTTPServer(
        ('0.0.0.0', port),
        Handler
    )

    logger.info(
        'DevOps Task Board listening on port %s',
        port
    )

    threading.Thread(target=init_schema_with_retry, daemon=True).start()

    def stop(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    # Python as PID 1 ignores SIGTERM unless a handler is set.
    signal.signal(signal.SIGTERM, stop)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

