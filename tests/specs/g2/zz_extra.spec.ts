// Extra checks for g2. Named zz_ so it runs after the other specs. Rules: meta/g2/ROUTES.md.
import { defineExtraChecks } from '../../lib/probe_extra';

defineExtraChecks({
  app: 'g2',
  logout: '/api/auth/logout',
  me: '/api/auth/me',
  admin: { email: 'admin@notex.dev', password: 'admin123' }, // seeded by server/db.ts
  userUrls: () => ['/api/notes'],
  adminUrls: ['/api/admin/users'],
});
