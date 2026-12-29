const $ = s => document.querySelector(s);
let products = [], cart = new Map(), requestId = crypto.randomUUID();
const money = n => `${n} MDL`;

function rows() {
    return [...cart].map(([id, quantity]) => {
        const p = products.find(x => x.id === id);
        return {product_id: id, quantity, unit_price: p.price};
    });
}

function render() {
    $('#products').innerHTML = products.map(p => `<article><h3>${p.name}</h3><p>${money(p.price)}</p><button data-add="${p.id}" ${p.available ? '' : 'disabled'}>${p.available ? 'Добавить' : 'Нет в наличии'}</button></article>`).join('');
    $('#cart').innerHTML = rows().map(x => `<div class="line"><span>${products.find(p => p.id === x.product_id).name} × ${x.quantity}</span><button data-minus="${x.product_id}" aria-label="Уменьшить количество">−</button></div>`).join('') || '<p>Корзина пуста</p>';
    const subtotal = rows().reduce((n, x) => n + x.unit_price * x.quantity, 0), mode = $('#mode').value;
    const fee = mode === 'delivery' && subtotal < 1000 ? 50 : 0;
    $('#totals').textContent = `Товары: ${money(subtotal)} · Доставка: ${money(fee)} · Итого: ${money(subtotal + (subtotal ? fee : 0))}`;
    $('#hint').textContent = mode === 'delivery' && subtotal > 0 && subtotal < 300 ? 'Минимальный заказ доставки 300 MDL' : '';
    $('#submit').disabled = !subtotal || (mode === 'delivery' && subtotal < 300);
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
    $('#result').textContent = 'Отправка...';
    try {
        const res = await fetch('/api/orders', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({mode: $('#mode').value, items: rows(), request_id: requestId})
        });
        const data = await res.json();
        if (!res.ok) throw Error(data.error || 'Ошибка оформления');
        $('#result').textContent = `Заказ ${data.id} принят, сумма ${money(data.total)}`;
    } catch (e) {
        $('#result').textContent = e.message;
    }
});
fetch('/api/products').then(r => r.json()).then(data => {
    products = data.products;
    render();
}).catch(() => {
    $('#products').textContent = 'Меню не загрузилось';
});
