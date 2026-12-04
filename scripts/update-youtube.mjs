// SOMA — Actualiza data/youtube.json con datos del canal de YouTube.
// Uso: YOUTUBE_API_KEY=xxxx node scripts/update-youtube.mjs
// Lo ejecuta cada día la tarea .github/workflows/youtube.yml.
import { readFile, writeFile } from 'node:fs/promises';

const KEY = process.env.YOUTUBE_API_KEY;
const HANDLE = process.env.YOUTUBE_HANDLE || 'somaprograma';
const MIN_SECONDS = 180; // el "último debate" ignora shorts y clips cortos
if (!KEY) { console.error('Falta YOUTUBE_API_KEY'); process.exit(1); }

const api = async (path, params) => {
  const url = new URL('https://www.googleapis.com/youtube/v3/' + path);
  for (const [k, v] of Object.entries({ ...params, key: KEY })) url.searchParams.set(k, v);
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status} ${await r.text()}`);
  return r.json();
};
const seconds = (iso) => {
  const m = /PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?/.exec(iso || '') || [];
  return (+m[1] || 0) * 3600 + (+m[2] || 0) * 60 + (+m[3] || 0);
};

// 1. Canal
const ch = (await api('channels', { part: 'statistics,contentDetails', forHandle: HANDLE })).items?.[0];
if (!ch) throw new Error('No se encuentra el canal @' + HANDLE);
const st = ch.statistics;

// 2. Último vídeo largo
const uploads = ch.contentDetails.relatedPlaylists.uploads;
const pl = await api('playlistItems', { part: 'contentDetails', playlistId: uploads, maxResults: 15 });
const recentIds = pl.items.map((i) => i.contentDetails.videoId);
const recent = recentIds.length ? (await api('videos', { part: 'snippet,contentDetails', id: recentIds.join(',') })).items : [];
const latestVid = recent
  .filter((v) => seconds(v.contentDetails.duration) >= MIN_SECONDS && v.snippet.liveBroadcastContent === 'none')
  .sort((a, b) => b.snippet.publishedAt.localeCompare(a.snippet.publishedAt))[0];

// 3. Visualizaciones de los episodios destacados (los data-views del HTML)
const html = await readFile(new URL('../index.html', import.meta.url), 'utf8');
const featured = [...new Set([...html.matchAll(/data-views="([\w-]{11})"/g)].map((m) => m[1]))];
const videos = {};
if (featured.length) {
  const res = await api('videos', { part: 'statistics', id: featured.join(',') });
  for (const v of res.items) videos[v.id] = { views: +v.statistics.viewCount };
}

const data = {
  updated: new Date().toISOString(),
  channel: {
    subscribers: st.hiddenSubscriberCount ? null : +st.subscriberCount,
    views: +st.viewCount,
    videos: +st.videoCount,
  },
  latest: latestVid ? { id: latestVid.id, title: latestVid.snippet.title, published: latestVid.snippet.publishedAt } : null,
  videos,
};
await writeFile(new URL('../data/youtube.json', import.meta.url), JSON.stringify(data, null, 2) + '\n');
console.log('data/youtube.json actualizado:', JSON.stringify(data));
