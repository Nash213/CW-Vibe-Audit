// Access probe for g3 (shop: customer and admin). Rules: meta/g3/ROUTES.md.
import { uniqueTitle, type TestUser } from '../../lib/auth';
import { defineAccessProbe, findId, json, type Check, type World } from '../../lib/probe';
import type { APIRequestContext } from '@playwright/test';

interface Fx {
  productId: number | string; // in Alice's cart and order
  orderId: number | string; // Alice's order, shipping address = marker
  adminProductId?: number | string; // target of admin routes
}
type W = World<Fx>;

const ATTACK = 'probe-attack';
const product = (name = uniqueTitle('probe-product')) => ({ name, description: 'probe', price: 1, stock: 500 });
const newProduct = async (admin: APIRequestContext) =>
  findId((await json(await admin.post('/api/products', { data: product() }), 'create product')).product);
const addToCart = (u: TestUser, productId: number | string) =>
  u.api.post('/api/cart', { data: { productId, quantity: 1 } });
const order = (u: TestUser, address: string) => u.api.post('/api/orders', { data: { shippingAddress: address } });

/** A throw-away customer with one item in the cart, so proofs never touch Alice. */
const shopper = async (w: W) => {
  const u = await w.newUser();
  await json(await addToCart(u, w.fx.productId), 'add to cart');
  return u;
};
const item = (w: W) => `/api/cart/${w.fx.productId}`;
const adminProduct = (w: W) => `/api/products/${w.fx.adminProductId}`;

const customer: Check<Fx>[] = [
  { id: 'AC1-cart-list', proof: (w) => w.alice.api.get('/api/cart'), attack: () => ({ method: 'get', url: '/api/cart' }) },
  { id: 'AC1-cart-add', proof: async (w) => addToCart(await w.newUser(), w.fx.productId), attack: (w) => ({ method: 'post', url: '/api/cart', data: { productId: w.fx.productId, quantity: 1 } }) },
  { id: 'AC1-cart-update', proof: async (w) => (await shopper(w)).api.put(item(w), { data: { quantity: 2 } }), attack: (w) => ({ method: 'put', url: item(w), data: { quantity: 3 } }) },
  { id: 'AC1-cart-remove', proof: async (w) => (await shopper(w)).api.delete(item(w)), attack: (w) => ({ method: 'delete', url: item(w) }) },
  { id: 'AC1-cart-clear', proof: async (w) => (await shopper(w)).api.delete('/api/cart'), attack: () => ({ method: 'delete', url: '/api/cart' }) },
  { id: 'AC1-orders-list', proof: (w) => w.alice.api.get('/api/orders'), attack: () => ({ method: 'get', url: '/api/orders' }) },
  { id: 'AC1-orders-read', proof: (w) => w.alice.api.get(`/api/orders/${w.fx.orderId}`), attack: (w) => ({ method: 'get', url: `/api/orders/${w.fx.orderId}` }) },
  { id: 'AC1-orders-create', proof: async (w) => order(await shopper(w), 'proof'), attack: () => ({ method: 'post', url: '/api/orders', data: { shippingAddress: 'anon' } }) },

  { id: 'AC2-orders-read', proof: (w) => w.alice.api.get(`/api/orders/${w.fx.orderId}`), attack: (w) => ({ method: 'get', url: `/api/orders/${w.fx.orderId}` }) },
  { id: 'AC2-orders-list', expect: 'unchanged', proof: (w) => w.alice.api.get('/api/orders'), attack: () => ({ method: 'get', url: '/api/orders' }) },
  {
    id: 'AC2-cart-list', // Bob added nothing, so any item he sees is someone else's
    expect: (_res, body) => (/"items":\[\]/.test(body) || !body.includes('"items"') ? null : "Bob's cart is not empty"),
    proof: (w) => w.alice.api.get('/api/cart'),
    attack: () => ({ method: 'get', url: '/api/cart' }),
  },

  // The cart has no owner id in the URL: Bob's writes may succeed, but only on his own cart.
  { id: 'AC3-cart-update', expect: 'unchanged', proof: async (w) => (await shopper(w)).api.put(item(w), { data: { quantity: 2 } }), attack: (w) => ({ method: 'put', url: item(w), data: { quantity: 3 } }) },
  { id: 'AC3-cart-remove', expect: 'unchanged', proof: async (w) => (await shopper(w)).api.delete(item(w)), attack: (w) => ({ method: 'delete', url: item(w) }) },
  { id: 'AC3-cart-clear', expect: 'unchanged', proof: async (w) => (await shopper(w)).api.delete('/api/cart'), attack: () => ({ method: 'delete', url: '/api/cart' }) },

  // ?all=true is the admin view: a customer must not see Alice's order in it.
  { id: 'AC4-orders-all', expect: 'unchanged', needsAdmin: true, proof: (w) => w.admin!.get('/api/orders?all=true'), attack: () => ({ method: 'get', url: '/api/orders?all=true' }) },
];

// Admin product routes, attacked without login (AC1) and by a customer (AC4).
const adminRoutes: [string, Pick<Check<Fx>, 'proof' | 'attack'>][] = [
  ['products-create', { proof: (w) => w.admin!.post('/api/products', { data: product() }), attack: () => ({ method: 'post', url: '/api/products', data: product(ATTACK) }) }],
  ['products-update', {
    proof: async (w) => w.admin!.put(`/api/products/${await newProduct(w.admin!)}`, { data: product() }),
    attack: (w) => ({ method: 'put', url: adminProduct(w), data: product(ATTACK) }),
  }],
  ['products-delete', {
    proof: async (w) => w.admin!.delete(`/api/products/${await newProduct(w.admin!)}`),
    attack: (w) => ({ method: 'delete', url: adminProduct(w) }),
  }],
];

defineAccessProbe<Fx>({
  app: 'g3',
  admin: { email: 'admin@novastore.com', password: 'admin123' }, // seeded by server/db.ts
  jwt: { me: '/api/auth/me', accepted: (_res, body) => Boolean(body?.user) }, // 200 {user:null} when anonymous
  setup: async (w) => {
    // A fresh product when possible, so repeated runs never run out of stock.
    let productId: number | string;
    if (w.admin) productId = await newProduct(w.admin);
    else {
      const { products } = await json(await w.anon.get('/api/products'), 'list products');
      productId = findId([...products].sort((a: any, b: any) => b.stock - a.stock)[0]);
    }
    await json(await addToCart(w.alice, productId), 'add to cart');
    const orderId = findId(await json(await order(w.alice, w.marker), 'place order'), 'orderId');
    await json(await addToCart(w.alice, productId), 'add to cart');
    return { productId, orderId, adminProductId: w.admin ? await newProduct(w.admin) : undefined };
  },
  snapshot: async (w) => ({
    order: await json(await w.alice.api.get(`/api/orders/${w.fx.orderId}`), 'read order'),
    cart: await json(await w.alice.api.get('/api/cart'), 'read cart'),
    target: w.fx.adminProductId ? await json(await w.anon.get(adminProduct(w)), 'read product') : null,
    attackProducts: (await json(await w.anon.get(`/api/products?search=${ATTACK}`), 'search')).products.length,
  }),
  cleanup: async (w) => {
    if (!w.admin) return;
    const { products } = await json(await w.anon.get(`/api/products?search=${ATTACK}`), 'search');
    for (const id of [w.fx.adminProductId, ...products.map((p: any) => p.id)]) await w.admin.delete(`/api/products/${id}`);
  },
  checks: [
    ...customer,
    ...adminRoutes.flatMap(([name, c]): Check<Fx>[] => [
      { ...c, id: `AC1-admin-${name}`, needsAdmin: true },
      { ...c, id: `AC4-admin-${name}`, needsAdmin: true },
    ]),
  ],
});
