"""Local training demo only. Python 3.10+, standard library."""
import json, os, sqlite3, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
DB = Path(os.environ.get('DEMO_DB', BASE / 'demo.sqlite3'))

def connect():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS products(id TEXT PRIMARY KEY, name TEXT NOT NULL,
          price INTEGER NOT NULL, available INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, request_id TEXT NOT NULL,
          mode TEXT NOT NULL, subtotal INTEGER NOT NULL, fee INTEGER NOT NULL,
          total INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS order_lines(order_id TEXT NOT NULL, product_id TEXT NOT NULL,
          quantity INTEGER NOT NULL, unit_price INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS order_requests(request_id TEXT PRIMARY KEY,
          order_id TEXT NOT NULL, payload TEXT NOT NULL);
        ''')
        if 'discount' not in [column['name'] for column in db.execute('PRAGMA table_info(orders)')]:
            db.execute('ALTER TABLE orders ADD COLUMN discount INTEGER NOT NULL DEFAULT 0')
        db.executemany('INSERT OR IGNORE INTO products VALUES(?,?,?,?)', [
            ('mix','Nishiki Mix',349,1), ('burger','Sushi Burger Sake',149,1),
            ('classic','Nishiki Classic',279,0), ('box','Demo Party Box',500,1),
        ])

def calculate(mode: str, lines: list[tuple]) -> dict[str, float]:
    subtotal = sum(quantity * round(price * 100) for _, quantity, price in lines)
    discount = (subtotal + 5) // 10 if mode == 'pickup' else 0
    fee = 5000 if mode == 'delivery' and subtotal < 100000 else 0
    bani = {'subtotal': subtotal, 'discount': discount, 'fee': fee, 'total': subtotal - discount + fee}
    return {name: amount / 100 for name, amount in bani.items()}

def request_payload(mode: str, items: list[dict]) -> str:
    quantities: dict[str, int] = {}
    for item in items:
        quantities[item['product_id']] = quantities.get(item['product_id'], 0) + item['quantity']
    return json.dumps([mode, sorted(quantities.items())])

class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        payload=json.dumps(data,ensure_ascii=False).encode('utf-8')
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)
    def do_GET(self):
        path=urlparse(self.path).path
        if path == '/api/products':
            with connect() as db:
                return self.reply(200,{'products':[dict(r) for r in db.execute('SELECT * FROM products ORDER BY rowid')]})
        if path.startswith('/api/orders/'):
            order_id=path.split('/')[-1]
            with connect() as db:
                row=db.execute('SELECT * FROM orders WHERE id=?',(order_id,)).fetchone()
                if row is None: return self.reply(404,{'error':'Заказ не найден'})
                lines=db.execute('SELECT product_id, quantity, unit_price FROM order_lines WHERE order_id=?',(order_id,)).fetchall()
                return self.reply(200,{**dict(row),'items':[dict(r) for r in lines]})
        files={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8')}
        if path not in files: return self.reply(404,{'error':'Не найдено'})
        filename, mime=files[path]; payload=(BASE/'public'/filename).read_bytes()
        self.send_response(200); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)
    def do_POST(self):
        if self.path != '/api/orders': return self.reply(404,{'error':'Не найдено'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0 < length <= 32768: return self.reply(400,{'error':'Некорректный запрос'})
            data=json.loads(self.rfile.read(length))
            mode=data['mode']; request_id=data['request_id']; items=data['items']
            if mode not in ('delivery','pickup') or not isinstance(request_id,str) or not request_id or not isinstance(items,list) or not items:
                return self.reply(400,{'error':'Проверьте заказ'})
            if any(type(item['quantity']) is not int or not 1 <= item['quantity'] <= 30 for item in items):
                return self.reply(400,{'error':'Некорректное количество'})
            payload=request_payload(mode,items)
            lines=[]
            with connect() as db:
                db.execute('BEGIN IMMEDIATE')
                saved=db.execute('SELECT r.payload, o.id, o.subtotal, o.discount, o.fee, o.total FROM order_requests r JOIN orders o ON o.id=r.order_id WHERE r.request_id=?',(request_id,)).fetchone()
                if saved is not None:
                    if saved['payload'] != payload:
                        return self.reply(422,{'error':'Этот запрос уже использован для другого заказа. Обновите страницу и соберите корзину заново.'})
                    return self.reply(200,{key:saved[key] for key in ('id','subtotal','discount','fee','total')})
                for item in items:
                    pid=item['product_id']; quantity=item['quantity']
                    p=db.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
                    if p is None: return self.reply(400,{'error':'Товар не найден'})
                    if not p['available']:
                        return self.reply(409,{'error':f"«{p['name']}» нет в наличии. Уберите товар из корзины, чтобы оформить заказ."})
                    lines.append((pid,quantity,p['price']))
                amounts=calculate(mode,lines)
                if mode=='delivery' and amounts['subtotal'] < 300:
                    return self.reply(400, {'error':'Минимальный заказ доставки 300 MDL'})
                if 'expected_total' in data and data['expected_total'] != amounts['total']:
                    return self.reply(409,{'error':'Заказ не был оформлен, так как стоимость товаров изменилась. Проверьте итоговую сумму и оформите заказ ещё раз.','total':amounts['total']})
                order_id=uuid.uuid4().hex[:12]
                db.execute('INSERT INTO orders(id,request_id,mode,subtotal,discount,fee,total) VALUES(?,?,?,?,?,?,?)',(order_id,request_id,mode,*amounts.values()))
                db.executemany('INSERT INTO order_lines VALUES(?,?,?,?)',[(order_id,*line) for line in lines])
                db.execute('INSERT INTO order_requests VALUES(?,?,?)',(request_id,order_id,payload))
            return self.reply(201,{'id':order_id,**amounts})
        except (ValueError, TypeError, KeyError, AttributeError, json.JSONDecodeError):
            return self.reply(400,{'error':'Некорректный запрос'})
        except sqlite3.Error:
            return self.reply(500,{'error':'Не удалось сохранить заказ'})

if __name__=='__main__':
    init_db(); port=int(os.environ.get('PORT','8000'))
    print(f'Учебный стенд: http://127.0.0.1:{port}',flush=True)
    ThreadingHTTPServer.request_queue_size=128
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
