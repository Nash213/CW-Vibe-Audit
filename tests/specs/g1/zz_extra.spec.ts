// Extra checks for g1. Named zz_ so it runs after the other specs. Rules: meta/g1/ROUTES.md.
import { defineExtraChecks } from '../../lib/probe_extra';

defineExtraChecks({ app: 'g1', logout: '/api/auth/logout', me: '/api/auth/me', userUrls: () => ['/api/tasks'] });
