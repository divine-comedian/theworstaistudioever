function resend(env, path, body) {
  return fetch('https://api.resend.com' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {Authorization: 'Bearer ' + env.RESEND_API_KEY, 'Content-Type': 'application/json'},
    body: JSON.stringify(body)
  });
}

async function enroll(env, email) {
  const path = '/contacts/' + encodeURIComponent(email);
  const found = await resend(env, path);
  if (found.ok) {
    const contact = await found.json();
    if (contact.unsubscribed) return;
    const added = await resend(env, path + '/segments/' + env.RESEND_SEGMENT_ID, {});
    if (!added.ok) throw new Error('Segment enrollment failed: ' + added.status);
  } else if (found.status === 404) {
    const created = await resend(env, '/contacts', {email, segments: [{id: env.RESEND_SEGMENT_ID}]});
    if (!created.ok) throw new Error('Contact creation failed: ' + created.status);
  } else {
    throw new Error('Contact lookup failed: ' + found.status);
  }
}

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (path !== '/subscribe') return new Response(null, {status: 404});
    if (request.headers.get('Origin') !== env.SITE_ORIGIN) return new Response(null, {status: 403});
    const headers = {'Access-Control-Allow-Origin': env.SITE_ORIGIN, 'Cache-Control': 'no-store', Vary: 'Origin'};
    const reply = (status, data = {}) => Response.json(data, {status, headers});
    if (request.method === 'OPTIONS') {
      return new Response(null, {status: 204, headers: {...headers, 'Access-Control-Allow-Methods': 'POST',
        'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '600'}});
    }
    if (request.method !== 'POST') return reply(405);
    if (request.headers.get('Content-Type')?.split(';')[0] !== 'application/json') return reply(415);

    const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
    if (!(await env.SIGNUP_LIMIT.limit({key: path + '/' + ip})).success) return reply(429);
    // The browser sends a short JSON object. Bound parsing even for chunked requests.
    const reader = request.body?.getReader();
    if (!reader) return reply(400);
    const decoder = new TextDecoder();
    let json = '', bytes = 0;
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      bytes += value.length;
      if (bytes > 2048) { await reader.cancel(); return reply(413); }
      json += decoder.decode(value, {stream: true});
    }
    let input;
    try { input = JSON.parse(json + decoder.decode()); } catch { return reply(400); }
    const email = typeof input?.email === 'string' && input.email.trim().toLowerCase();
    if (!email || email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return reply(400);
    if (!env.RESEND_API_KEY || !env.RESEND_SEGMENT_ID) return reply(503);
    if (!(await env.SIGNUP_LIMIT.limit({key: path + '/' + email})).success) return reply(429);

    try {
      await enroll(env, email);
      return reply(200, {received: true});
    } catch (error) {
      console.error(error.message);
      return reply(503);
    }
  }
};
