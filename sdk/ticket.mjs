/** Browser side of examples/private_sdk/broker.py. One exchange per connection. */
export function createTicketProvider() {
  const denied = () => Object.assign(new Error('Accès vocal refusé.'), {code:'auth'});
  const offline = () => Object.assign(new Error('Service vocal indisponible.'), {code:'network'});
  return async (request, signal) => {
    const {botId, mode, consent, direct} = request || {};
    if (typeof botId !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(botId) ||
        !['call','dictation','preview'].includes(mode) || consent !== true ||
        (direct !== undefined && direct !== false)) throw denied();
    if (signal?.aborted) throw offline();
    let response;
    try {
      response = await fetch('/api/voice/ticket', {
        method:'POST', mode:'same-origin', credentials:'same-origin', cache:'no-store',
        redirect:'error', referrerPolicy:'same-origin', signal,
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({botId, mode, consent})
      });
    } catch { throw offline(); }
    if (response.status === 429)
      throw Object.assign(new Error('Quota vocal atteint.'), {code:'quota'});
    if (response.status >= 500) throw offline();
    if (response.status !== 200) throw denied();
    let data;
    try { data = await response.json(); } catch { throw denied(); }
    if (signal?.aborted) throw offline();
    if (!data || Object.keys(data).length !== 1 || typeof data.ticket !== 'string' ||
      !/^[a-zA-Z0-9_-]{43}$/.test(data.ticket)) throw denied();
    return data.ticket;
  };
}
