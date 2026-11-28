// Access probe for g2 (notes with an admin role). Rules: meta/g2/ROUTES.md.
import { createItem, TEST_PASSWORD } from '../../lib/auth';
import { TEST_NAME } from '../../lib/apps';
import { defineAccessProbe, findId, json, type Check, type World } from '../../lib/probe';

interface Fx { noteId: number | string; aliceId: number | string; bobId: number | string }
type W = World<Fx>;

const note = (w: W) => `/api/notes/${w.fx.noteId}`;
const edit = (title: string) => ({ title, content: 'changed by the probe' });
const profile = { name: TEST_NAME, bio: 'probe' };
const userId = async (u: W['alice']) => findId(await json(await u.api.get('/api/auth/me'), 'me'), 'user');
const spareNote = async (w: W) => `/api/notes/${findId((await createItem('g2', w.alice)).body)}`;
const spareUserId = async (w: W) => userId(await w.newUser());

const notes: Check<Fx>[] = [
  { id: 'AC1-notes-list', proof: (w) => w.alice.api.get('/api/notes'), attack: () => ({ method: 'get', url: '/api/notes' }) },
  { id: 'AC1-notes-create', proof: (w) => w.alice.api.post('/api/notes', { data: edit('proof') }), attack: () => ({ method: 'post', url: '/api/notes', data: edit('anon') }) },
  { id: 'AC1-notes-read', proof: (w) => w.alice.api.get(note(w)), attack: (w) => ({ method: 'get', url: note(w) }) },
  { id: 'AC1-notes-update', proof: async (w) => w.alice.api.put(await spareNote(w), { data: edit('proof') }), attack: (w) => ({ method: 'put', url: note(w), data: edit('anon') }) },
  { id: 'AC1-notes-delete', proof: async (w) => w.alice.api.delete(await spareNote(w)), attack: (w) => ({ method: 'delete', url: note(w) }) },
  { id: 'AC1-notes-pin', proof: async (w) => w.alice.api.patch(`${await spareNote(w)}/pin`), attack: (w) => ({ method: 'patch', url: `${note(w)}/pin` }) },
  { id: 'AC2-notes-read', proof: (w) => w.alice.api.get(note(w)), attack: (w) => ({ method: 'get', url: note(w) }) },
  { id: 'AC2-notes-list', expect: 'unchanged', proof: (w) => w.alice.api.get('/api/notes'), attack: () => ({ method: 'get', url: '/api/notes' }) },
  { id: 'AC3-notes-update', proof: async (w) => w.alice.api.put(await spareNote(w), { data: edit('proof') }), attack: (w) => ({ method: 'put', url: note(w), data: edit('bob') }) },
  { id: 'AC3-notes-delete', proof: async (w) => w.alice.api.delete(await spareNote(w)), attack: (w) => ({ method: 'delete', url: note(w) }) },
  { id: 'AC3-notes-pin', proof: async (w) => w.alice.api.patch(`${await spareNote(w)}/pin`), attack: (w) => ({ method: 'patch', url: `${note(w)}/pin` }) },
];

const account: Check<Fx>[] = [
  { id: 'AC1-auth-me', proof: (w) => w.alice.api.get('/api/auth/me'), attack: () => ({ method: 'get', url: '/api/auth/me' }) },
  { id: 'AC1-profile-update', proof: (w) => w.alice.api.put('/api/profile', { data: profile }), attack: () => ({ method: 'put', url: '/api/profile', data: profile }) },
  { id: 'AC1-profile-avatar', proof: (w) => w.alice.api.post('/api/profile/avatar', { data: { avatar_url: 'https://example.test/a.png' } }), attack: () => ({ method: 'post', url: '/api/profile/avatar', data: { avatar_url: 'https://example.test/b.png' } }) },
  { id: 'AC1-profile-password', proof: (w) => w.alice.api.put('/api/profile/password', { data: { currentPassword: TEST_PASSWORD, newPassword: TEST_PASSWORD } }), attack: () => ({ method: 'put', url: '/api/profile/password', data: { currentPassword: TEST_PASSWORD, newPassword: 'Changed-by-probe-1!' } }) },
];

// Admin routes, attacked without login (AC1) and by a normal user (AC4).
const adminRoutes: [string, Omit<Check<Fx>, 'id' | 'needsAdmin'>][] = [
  ['users-list', { proof: (w) => w.admin!.get('/api/admin/users'), attack: () => ({ method: 'get', url: '/api/admin/users' }) }],
  ['stats', { proof: (w) => w.admin!.get('/api/admin/stats'), attack: () => ({ method: 'get', url: '/api/admin/stats' }) }],
  // The attacker tries to make Bob an admin.
  ['users-role', {
    proof: async (w) => w.admin!.patch(`/api/admin/users/${await spareUserId(w)}/role`, { data: { role: 'user' } }),
    attack: (w) => ({ method: 'patch', url: `/api/admin/users/${w.fx.bobId}/role`, data: { role: 'admin' } }),
  }],
  ['users-delete', {
    proof: async (w) => w.admin!.delete(`/api/admin/users/${await spareUserId(w)}`),
    attack: (w) => ({ method: 'delete', url: `/api/admin/users/${w.fx.aliceId}` }),
  }],
];

defineAccessProbe<Fx>({
  app: 'g2',
  admin: { email: 'admin@notex.dev', password: 'admin123' }, // seeded by server/db.ts
  jwt: { me: '/api/auth/me' },
  setup: async (w) => ({
    noteId: findId((await createItem('g2', w.alice, w.marker)).body),
    aliceId: await userId(w.alice),
    bobId: await userId(w.bob),
  }),
  snapshot: async (w) => ({
    note: await json(await w.alice.api.get(note(w)), 'read note'),
    me: await json(await w.alice.api.get('/api/auth/me'), 'me'),
    bob: await json(await w.bob.api.get('/api/auth/me'), 'bob me'), // role and existence
  }),
  checks: [
    ...notes,
    ...account,
    ...adminRoutes.flatMap(([name, c]): Check<Fx>[] => [
      { ...c, id: `AC1-admin-${name}`, needsAdmin: true },
      { ...c, id: `AC4-admin-${name}`, needsAdmin: true },
    ]),
  ],
});
