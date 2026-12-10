// Only email owners who return a valid code are added to the weekly segment.
const quarterHour = 15 * 60 * 1000;
const encoder = new TextEncoder();

async function challenge(env, email, slot) {
  const key = await crypto.subtle.importKey('raw', encoder.encode(env.RESEND_API_KEY),
    {name: 'HMAC', hash: 'SHA-256'}, false, ['sign']);
  const input = JSON.stringify(['weekly-signup-v1', env.RESEND_SEGMENT_ID, email, slot]);
  const hash = await crypto.subtle.sign('HMAC', key, encoder.encode(input));
  const code = String(new DataView(hash).getUint32(0) % 100000000).padStart(8, '0');
  const id = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
  return {code, id};
}

function resend(env, path, body, headers = {}) {
  return fetch('https://api.resend.com' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {Authorization: 'Bearer ' + env.RESEND_API_KEY, 'Content-Type': 'application/json', ...headers},
    body: JSON.stringify(body)
  });
}

async function enroll(env, email) {
  const path = '/contacts/' + encodeURIComponent(email);
  const found = await resend(env, path);
  if (found.ok) {
    const contact = await found.json();
    if (contact.unsubscribed) return {subscribed: false};
    const added = await resend(env, path + '/segments/' + env.RESEND_SEGMENT_ID, {});
    if (!added.ok) throw new Error('Segment enrollment failed: ' + added.status);
  } else if (found.status === 404) {
    const created = await resend(env, '/contacts', {email, segments: [{id: env.RESEND_SEGMENT_ID}]});
    if (!created.ok) throw new Error('Contact creation failed: ' + created.status);
  } else {
    throw new Error('Contact lookup failed: ' + found.status);
  }
  return {subscribed: true};
}

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (!['/subscribe', '/confirm'].includes(path)) return new Response(null, {status: 404});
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
    if (!env.RESEND_API_KEY || !env.RESEND_SEGMENT_ID || !env.RESEND_FROM) return reply(503);
    if (!(await env.SIGNUP_LIMIT.limit({key: path + '/' + email})).success) return reply(429);

    const slot = Math.floor(Date.now() / quarterHour);
    const current = await challenge(env, email, slot);
    try {
      if (path === '/subscribe') {
        const sent = await resend(env, '/emails', {
          from: env.RESEND_FROM, to: [email], subject: 'Your weekly builds signup code',
          text: 'Enter ' + current.code + ' on the studio site to receive the weekly builds. This code is valid for 15 minutes. If you didn’t request it, you can ignore this email.'
        }, {'Idempotency-Key': 'weekly-signup/' + current.id + '/' + Math.floor(Date.now() / 60000)});
        if (!sent.ok) throw new Error('Confirmation email failed: ' + sent.status);
        return reply(200);
      }
      if (typeof input.code !== 'string' || !/^\d{8}$/.test(input.code)) return reply(422);
      if (input.code !== current.code && input.code !== (await challenge(env, email, slot - 1)).code) return reply(422);
      return reply(200, await enroll(env, email));
    } catch (error) {
      console.error(error.message);
      return reply(503);
    }
  }
};
