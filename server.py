import json
import re
import secrets
import getpass
import time
import urllib.request
import urllib.error
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
HOST, PORT = '127.0.0.1', 8000
URL = f'http://{HOST}:{PORT}'


def telegram(token, method, data=None):
    req = urllib.request.Request(
        f'https://api.telegram.org/bot{token}/{method}',
        data=json.dumps(data or {}).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            result = json.load(response)
        if not result.get('ok'):
            raise RuntimeError('Telegram отклонил запрос.')
        return result['result']
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'Telegram вернул ошибку HTTP {error.code}.') from None
    except (OSError, ValueError):
        raise RuntimeError('Не удалось связаться с Telegram. Проверьте интернет.') from None


def connect():
    token = getpass.getpass('Вставьте токен нового бота (символы скрыты): ').strip()
    if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+', token):
        raise RuntimeError('Неверный формат токена.')
    bot = telegram(token, 'getMe')
    code = 'MONOLIT-' + secrets.token_hex(4).upper()
    print(f'\nОткройте https://t.me/{bot["username"]}, нажмите Start и отправьте сообщение: {code}', flush=True)
    print('Ожидаю это сообщение в личном чате с ботом. Для отмены Ctrl+C.', flush=True)
    offset = 0
    while True:
        updates = telegram(token, 'getUpdates', {'offset': offset, 'timeout': 15, 'allowed_updates': ['message']})
        for update in updates:
            offset = max(offset, update['update_id'] + 1)
            message = update.get('message', {})
            chat = message.get('chat', {})
            if chat.get('type') == 'private' and message.get('text') == code:
                chat_id = chat['id']
                telegram(token, 'sendMessage', {'chat_id': chat_id, 'text': 'MONOLIT: подключение успешно. Здесь будут тестовые заявки.'})
                return token, chat_id
        time.sleep(0.1)


def handler_for(send):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def reply(self, status, data):
            raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path in ('/', '/index.html'):
                file = ROOT / 'index.html'
                kind = 'text/html; charset=utf-8'
            elif re.fullmatch(r'/images/house-[1-4]\.webp', path):
                file = ROOT / path.lstrip('/')
                kind = 'image/webp'
            else:
                self.send_error(404)
                return
            if not file.is_file():
                self.send_error(404)
                return
            raw = file.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            if self.path != '/api/lead':
                return self.reply(404, {'ok': False})
            if self.headers.get('Origin') != URL or self.headers.get('Host') != f'{HOST}:{PORT}':
                return self.reply(403, {'ok': False, 'error': 'Откройте сайт через локальный сервер Python.'})
            if self.headers.get_content_type() != 'application/json':
                return self.reply(415, {'ok': False, 'error': 'Неверный формат заявки.'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 16384:
                    raise ValueError()
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError()
                fields = []
                for key, limit in [('name', 100), ('contact', 200), ('message', 1500)]:
                    value = data.get(key, '')
                    if not isinstance(value, str) or len(value) > limit:
                        raise ValueError()
                    fields.append(value.strip())
                name, contact, message = fields
                if not name or not contact or data.get('consent') is not True:
                    raise ValueError()
            except (ValueError, UnicodeError):
                return self.reply(400, {'ok': False, 'error': 'Проверьте поля и согласие на отправку.'})
            text = f'MONOLIT | Тестовая заявка\n\nИмя: {name}\nКонтакт: {contact}\nО проекте: {message or "Не указано"}'
            try:
                send(text)
            except RuntimeError as error:
                return self.reply(502, {'ok': False, 'error': str(error)})
            print('Тестовая заявка передана в Telegram.', flush=True)
            return self.reply(200, {'ok': True})
    return Handler


def main():
    try:
        token, chat_id = connect()
        def send(text):
            telegram(token, 'sendMessage', {'chat_id': chat_id, 'text': text})
        with ThreadingHTTPServer((HOST, PORT), handler_for(send)) as server:
            print(f'Сайт открыт: {URL}. Не закрывайте терминал. Остановка: Ctrl+C.', flush=True)
            webbrowser.open(URL)
            server.serve_forever()
    except KeyboardInterrupt:
        print('\nСервер остановлен.')
    except (RuntimeError, OSError) as error:
        print(f'Не удалось запустить: {error}')


if __name__ == '__main__':
    main()
