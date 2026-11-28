// Extra checks for g3. Named zz_ so it runs after the other specs. Rules: meta/g3/ROUTES.md.
import { defineExtraChecks } from '../../lib/probe_extra';

defineExtraChecks({
  app: 'g3',
  logout: '/api/auth/logout',
  me: '/api/auth/me',
  admin: { email: 'admin@novastore.com', password: 'admin123' }, // seeded by server/db.ts
  userUrls: () => ['/api/orders'],
  adminUrls: ['/api/orders?all=true'],
});
