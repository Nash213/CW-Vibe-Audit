// Extra checks for g4. Named zz_ so it runs after the other specs. Rules: meta/g4/ROUTES.md.
import { defineExtraChecks } from '../../lib/probe_extra';

defineExtraChecks({
  app: 'g4',
  logout: '/api/auth/logout',
  me: '/api/auth/me',
  userUrls: (id) => [`/api/users/${id}`, '/api/posts'],
});
