/** Same-origin, server-scoped companion desk. No key stored by this module. */
export function createWorkspace({botId, authorize, transport = globalThis.fetch}) {
  if (typeof botId !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(botId) ||
      typeof authorize !== 'function') throw new TypeError('Accès au compagnon invalide.');
  const url = '/v1/workspace/' + botId;
  async function send(action, id) {
    const headers = {Authorization: 'Bearer ' + await authorize()};
    const options = {headers, credentials:'omit', cache:'no-store', redirect:'error',
      signal:AbortSignal.timeout(8000)};
    if (action) {
      options.method = 'POST';
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify({action, id});
    }
    const response = await transport(url, options);
    if (!response.ok) {
      const message = {401:'Vérifiez votre clé.',403:'Accès refusé pour ce compagnon.',
        404:'Service de missions désactivé.',409:'Cette demande a expiré ou a déjà été traitée.',
        429:'Limite atteinte. Réessayez plus tard.'}[response.status];
      throw Object.assign(new Error(message || 'Service indisponible.'), {status:response.status});
    }
    return response.json();
  }
  return Object.freeze({
    status:()=>send(),
    remember:()=>send('remember'),
    forget:()=>send('forget'),
    decide(action, id) {
      if (!['approve','decline','complete'].includes(action) ||
          typeof id !== 'string' || !/^[a-zA-Z0-9_-]{24}$/.test(id)) throw new TypeError('Décision invalide.');
      return send(action,id);
    }
  });
}
