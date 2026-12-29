const $ = s => document.querySelector(s);
let products = [], cart = new Map(), requestId = crypto.randomUUID(), sending = false;
const money = n => `${n} MDL`;

function rows() {
    return [...cart].map(([product_id, quantity]) => ({product_id, quantity}));
}

function totals() {
    const subtotal = rows().reduce((n, x) => n + products.find(p => p.id === x.product_id).price * x.quantity, 0);
    const fee = $('#mode').value === 'delivery' && subtotal < 1000 ? 50 : 0;
    return {subtotal, fee, total: subtotal + (subtotal ? fee : 0)};
}

async function loadMenu() {
    const res = await fetch('/api/products');
    if (!res.ok) throw Error('Меню не загрузилось');
    products = (await res.json()).products;
    render();
}

function render() {
    $('#products').innerHTML = products.map(p => `<article><h3>${p.name}</h3><p>${money(p.price)}</p><button data-add="${p.id}" ${p.available && !sending ? '' : 'disabled'}>${p.available ? 'Добавить' : 'Нет в наличии'}</button></article>`).join('');
    $('#cart').innerHTML = rows().map(x => `<div class="line"><span>${products.find(p => p.id === x.product_id).name} × ${x.quantity}</span><button data-minus="${x.product_id}" ${sending ? 'disabled' : ''} aria-label="Уменьшить количество">−</button></div>`).join('') || '<p>Корзина пуста</p>';
    const {subtotal, fee, total} = totals(), mode = $('#mode').value;
    $('#totals').textContent = `Товары: ${money(subtotal)} · Доставка: ${money(fee)} · Итого: ${money(total)}`;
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
        });
        const data = await res.json();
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
