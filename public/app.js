const $ = s => document.querySelector(s);
let products = [], cart = new Map(), requestId = crypto.randomUUID(), sending = false;
const money = n => `${Number.isInteger(n) ? n : n.toFixed(2).replace('.', ',')} MDL`;

const connectionLost = () => {
    throw Error('Не удалось получить ответ сервера. Нажмите «Оформить тестовый заказ» ещё раз: если заказ уже создан, второй не появится.');
};

function rows() {
    return [...cart].map(([product_id, quantity]) => ({product_id, quantity}));
}

function totals() {
    const mode = $('#mode').value;
    const subtotal = rows().reduce((n, x) => n + Math.round(products.find(p => p.id === x.product_id).price * 100) * x.quantity, 0);
    const discount = mode === 'pickup' ? Math.round(subtotal / 10) : 0;
    const fee = mode === 'delivery' && subtotal < 100000 ? 5000 : 0;
    const total = subtotal - discount + (subtotal ? fee : 0);
    return {subtotal: subtotal / 100, discount: discount / 100, fee: fee / 100, total: total / 100};
}

async function loadMenu() {
    const res = await fetch('/api/products').catch(() => null);
    if (!res?.ok) throw Error('Меню не загрузилось');
    products = (await res.json()).products;
    render();
}

function render() {
    $('#products').innerHTML = products.map(p => `<article><h3>${p.name}</h3><p>${money(p.price)}</p><button data-add="${p.id}" ${p.available && !sending ? '' : 'disabled'}>${p.available ? 'Добавить' : 'Нет в наличии'}</button></article>`).join('');
    $('#cart').innerHTML = rows().map(x => `<div class="line"><span>${products.find(p => p.id === x.product_id).name} × ${x.quantity}</span><button data-minus="${x.product_id}" ${sending ? 'disabled' : ''} aria-label="Уменьшить количество">−</button></div>`).join('') || '<p>Корзина пуста</p>';
    const {subtotal, discount, fee, total} = totals(), mode = $('#mode').value;
    const discountText = discount ? ` · Скидка 10%: −${money(discount)}` : '';
    $('#totals').textContent = `Товары: ${money(subtotal)}${discountText} · Доставка: ${money(fee)} · Итого: ${money(total)}`;
    $('#hint').textContent = mode === 'delivery' && subtotal > 0 && subtotal < 300 ? 'Минимальный заказ доставки 300 MDL' : '';
    $('#mode').disabled = sending;
    $('#submit').disabled = sending || !subtotal || (mode === 'delivery' && subtotal < 300);
}

function change(id, delta) {
    const n = (cart.get(id) || 0) + delta;
    if (n > 0) cart.set(id, n); else cart.delete(id);
    requestId = crypto.randomUUID();
    render();
}

document.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.add) change(b.dataset.add, 1);
    if (b.dataset.minus) change(b.dataset.minus, -1);
});
$('#mode').addEventListener('change', () => {
    requestId = crypto.randomUUID();
    render();
});

$('#submit').addEventListener('click', async () => {
    if (sending) return;
    sending = true;
    render();
    $('#result').textContent = 'Отправка...';
    try {
        const res = await fetch('/api/orders', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({mode: $('#mode').value, items: rows(), request_id: requestId, expected_total: totals().total})
        }).catch(connectionLost);
        const data = await res.json().catch(connectionLost);
        if (res.status === 409) {
            requestId = crypto.randomUUID();
            await loadMenu();
        }
        if (!res.ok) throw Error(data.error || 'Ошибка оформления');
        cart.clear();
        requestId = crypto.randomUUID();
        $('#result').textContent = `Заказ ${data.id} принят, сумма ${money(data.total)}`;
    } catch (e) {
        $('#result').textContent = e.message;
    } finally {
        sending = false;
        render();
    }
});
loadMenu().catch(() => {
    $('#products').textContent = 'Меню не загрузилось';
});
