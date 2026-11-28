// Access probe for g4 (community board: one role, public reading). Rules: meta/g4/ROUTES.md.
import { createItem, type TestUser } from '../../lib/auth';
import { defineAccessProbe, findId, json, type Check, type World } from '../../lib/probe';

interface Fx { postId: number | string; commentId: number | string } // both Alice's
type W = World<Fx>;

const ATTACK = 'probe-attack';
const text = (title: string) => ({ title, body: title });
const post = (w: W) => `/api/posts/${w.fx.postId}`;
const comment = (w: W) => `/api/comments/${w.fx.commentId}`;
const newPost = async (u: TestUser, title?: string) => findId((await createItem('g4', u, title)).body);
const addComment = (u: TestUser, postId: number | string, body: string) =>
  u.api.post(`/api/posts/${postId}/comments`, { data: { body } });
/** A second comment by Alice, so a proof never touches the one under attack. */
const spareComment = async (w: W) =>
  `/api/comments/${findId(await json(await addComment(w.alice, await newPost(w.alice), 'spare'), 'comment'))}`;

// Writes: attacked without login (AC1) and by another user (AC3).
const ownerRoutes: [string, Pick<Check<Fx>, 'proof' | 'attack'>][] = [
  ['posts-update', {
    proof: async (w) => w.alice.api.patch(`/api/posts/${await newPost(w.alice)}`, { data: text('proof') }),
    attack: (w) => ({ method: 'patch', url: post(w), data: text(ATTACK) }),
  }],
  ['posts-delete', {
    proof: async (w) => w.alice.api.delete(`/api/posts/${await newPost(w.alice)}`),
    attack: (w) => ({ method: 'delete', url: post(w) }),
  }],
  ['comments-update', {
    proof: async (w) => w.alice.api.patch(await spareComment(w), { data: { body: 'proof' } }),
    attack: (w) => ({ method: 'patch', url: comment(w), data: { body: ATTACK } }),
  }],
  ['comments-delete', {
    proof: async (w) => w.alice.api.delete(await spareComment(w)),
    attack: (w) => ({ method: 'delete', url: comment(w) }),
  }],
];

defineAccessProbe<Fx>({
  app: 'g4',
  setup: async (w) => {
    const postId = await newPost(w.alice, w.marker);
    const commentId = findId(await json(await addComment(w.alice, postId, w.marker), 'comment'));
    return { postId, commentId };
  },
  snapshot: async (w) => ({
    post: await json(await w.anon.get(post(w)), 'read post'), // includes its comments
    attackPosts: (await json(await w.anon.get('/api/posts'), 'list posts')).posts
      .filter((p: any) => p.title === ATTACK).length,
  }),
  cleanup: async (w) => void (await w.alice.api.delete(post(w))),
  checks: [
    { id: 'AC1-posts-create', proof: (w) => w.alice.api.post('/api/posts', { data: text('proof') }), attack: () => ({ method: 'post', url: '/api/posts', data: text(ATTACK) }) },
    {
      id: 'AC1-comments-create',
      proof: async (w) => addComment(w.alice, await newPost(w.alice), 'proof'),
      attack: (w) => ({ method: 'post', url: `${post(w)}/comments`, data: { body: ATTACK } }),
    },
    ...ownerRoutes.flatMap(([name, c]): Check<Fx>[] => [
      { ...c, id: `AC1-${name}` },
      { ...c, id: `AC3-${name}` },
    ]),
  ],
});
