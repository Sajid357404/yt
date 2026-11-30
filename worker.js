/**
 * Finance Shorts & Long-Form Studio — Secure Cloudflare Worker Backend (v2.6)
 * Includes:
 *   - HTTP API proxy for your Studio website (GitHub Pages)
 *   - Reliable `scheduled()` Cron Trigger handler for 4 Shorts + 2 Long-Form Daily
 *     (Add 1 Cron Trigger in Cloudflare: `0 1,7,11,13,15,17 * * *`)
 */

const VALID_FORMATS = new Set([
  "Short (1-Min 9:16)",
  "Long-Form (8-10 Min 16:9)",
]);

const VALID_MODES = new Set([
  "Live Finance News (Auto)",
  "Economics & Macro (20,000+ Topics)",
  "Business & Strategy (20,000+ Topics)",
  "Classic Finance Book Lesson (Auto)",
]);

const VALID_VOICES = new Set([
  "en-US-AndrewNeural (American Male)",
  "en-US-AvaNeural (American Female)",
  "en-GB-RyanNeural (British Male)",
]);

// 6 Daily Scheduled Slots (UTC Hour -> Format & Research Mode)
// Bangladesh Time = UTC + 6
const SCHEDULE_SLOTS_UTC = {
  1:  { video_format: "Short (1-Min 9:16)",        research_mode: "Live Finance News (Auto)" },            // 7:00 AM BDT
  7:  { video_format: "Long-Form (8-10 Min 16:9)", research_mode: "Economics & Macro (20,000+ Topics)" },  // 1:00 PM BDT
  11: { video_format: "Short (1-Min 9:16)",        research_mode: "Business & Strategy (20,000+ Topics)" },// 5:00 PM BDT
  13: { video_format: "Short (1-Min 9:16)",        research_mode: "Classic Finance Book Lesson (Auto)" },  // 7:00 PM BDT
  15: { video_format: "Long-Form (8-10 Min 16:9)", research_mode: "Business & Strategy (20,000+ Topics)" },// 9:00 PM BDT
  17: { video_format: "Short (1-Min 9:16)",        research_mode: "Economics & Macro (20,000+ Topics)" },  // 11:00 PM BDT
};

const lastDispatchByClient = new Map();
const DISPATCH_COOLDOWN_MS = 20_000;

function corsHeaders(request, env) {
  const origin = request.headers.get("Origin") || "";
  const allowed = (env.ALLOWED_ORIGIN || "*").trim();
  const allowOrigin = allowed === "*" || origin === allowed ? origin || "*" : allowed;
  return {
    "Access-Control-Allow-Origin": allowOrigin,
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, X-Studio-Pin",
    "Access-Control-Max-Age": "86400",
    Vary: "Origin",
  };
}

function jsonResponse(data, status, request, env) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", ...corsHeaders(request, env) },
  });
}

function isAuthorized(request, env) {
  const expected = (env.STUDIO_PIN || "").trim();
  if (!expected) return false;
  const provided = (request.headers.get("X-Studio-Pin") || "").trim();
  if (provided.length !== expected.length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i++) diff |= provided.charCodeAt(i) ^ expected.charCodeAt(i);
  return diff === 0;
}

function ghHeaders(env) {
  return {
    Accept: "application/vnd.github+json",
    Authorization: `Bearer ${env.GITHUB_TOKEN}`,
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "FinanceShortsStudio-Worker/2.6",
  };
}

async function dispatchGitHubWorkflow(env, inputs) {
  const owner = env.GITHUB_OWNER;
  const repo = env.GITHUB_REPO;
  const workflow = env.WORKFLOW_FILE || "main.yml";
  return fetch(
    `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`,
    {
      method: "POST",
      headers: { ...ghHeaders(env), "Content-Type": "application/json" },
      body: JSON.stringify({
        ref: env.GITHUB_BRANCH || "main",
        inputs,
      }),
    }
  );
}

export default {
  // 1. Reliable Cloudflare Cron Trigger Handler (never dropped like GitHub cron!)
  async scheduled(event, env, ctx) {
    if (!env.GITHUB_TOKEN || !env.GITHUB_OWNER || !env.GITHUB_REPO) {
      console.error("Scheduled trigger skipped: missing GitHub configuration.");
      return;
    }
    const utcHour = new Date(event.scheduledTime || Date.now()).getUTCHours();
    const slot = SCHEDULE_SLOTS_UTC[utcHour] || {
      video_format: "Short (1-Min 9:16)",
      research_mode: "Live Finance News (Auto)",
    };

    const inputs = {
      video_format: slot.video_format,
      research_mode: slot.research_mode,
      custom_input: "",
      voice: "en-US-AndrewNeural (American Male)",
      add_music: "true",
      auto_upload: "true",
      channel_name: env.CHANNEL_NAME || "FBE Brief",
    };

    ctx.waitUntil(
      dispatchGitHubWorkflow(env, inputs).then(async (res) => {
        if (!res.ok) {
          console.error(`Cron dispatch failed (${res.status}): ${await res.text()}`);
        } else {
          console.log(`Cron dispatched UTC ${utcHour}:00 -> ${slot.video_format} | ${slot.research_mode}`);
        }
      })
    );
  },

  // 2. HTTP API Handler for Studio Dashboard
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(request, env) });
    }

    if (path === "/api/health" && request.method === "GET") {
      return jsonResponse(
        {
          ok: true,
          service: "Finance Studio Worker v2.6 (Cron Ready)",
          repo: `${env.GITHUB_OWNER || ""}/${env.GITHUB_REPO || ""}`,
          workflow: env.WORKFLOW_FILE || "main.yml",
        },
        200, request, env
      );
    }

    if (!isAuthorized(request, env)) {
      return jsonResponse({ error: "Unauthorized: invalid or missing Studio PIN." }, 401, request, env);
    }
    if (!env.GITHUB_TOKEN || !env.GITHUB_OWNER || !env.GITHUB_REPO) {
      return jsonResponse({ error: "Worker misconfigured: missing GitHub secrets/vars." }, 500, request, env);
    }

    const owner = env.GITHUB_OWNER;
    const repo = env.GITHUB_REPO;
    const workflow = env.WORKFLOW_FILE || "main.yml";

    if (path === "/api/dispatch" && request.method === "POST") {
      const clientIp = request.headers.get("CF-Connecting-IP") || "client";
      const now = Date.now();
      const prev = lastDispatchByClient.get(clientIp) || 0;
      if (now - prev < DISPATCH_COOLDOWN_MS) {
        const waitSec = Math.ceil((DISPATCH_COOLDOWN_MS - (now - prev)) / 1000);
        return jsonResponse({ error: `Cooldown active. Please wait ${waitSec}s.` }, 429, request, env);
      }

      let body;
      try { body = await request.json(); } catch { return jsonResponse({ error: "Invalid JSON body." }, 400, request, env); }

      const videoFormat = VALID_FORMATS.has(body.video_format) ? body.video_format : "Short (1-Min 9:16)";
      const researchMode = VALID_MODES.has(body.research_mode) ? body.research_mode : "Live Finance News (Auto)";
      const voice = VALID_VOICES.has(body.voice) ? body.voice : "en-US-AndrewNeural (American Male)";
      const customInput = String(body.custom_input || "").trim().slice(0, 12000);
      const channelName = String(body.channel_name || "").trim().slice(0, 40);
      const addMusic = body.add_music === false ? "false" : "true";
      const autoUpload = body.auto_upload === false ? "false" : "true";

      const ghRes = await dispatchGitHubWorkflow(env, {
        video_format: videoFormat,
        research_mode: researchMode,
        custom_input: customInput,
        voice,
        add_music: addMusic,
        auto_upload: autoUpload,
        channel_name: channelName,
      });

      if (!ghRes.ok) {
        const errText = await ghRes.text();
        return jsonResponse({ error: `GitHub dispatch failed (${ghRes.status}): ${errText.slice(0, 220)}` }, ghRes.status, request, env);
      }

      lastDispatchByClient.set(clientIp, now);
      return jsonResponse({ ok: true, video_format: videoFormat, dispatched_at: new Date().toISOString() }, 202, request, env);
    }

    if (path === "/api/runs" && request.method === "GET") {
      const ghRes = await fetch(
        `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${encodeURIComponent(workflow)}/runs?per_page=15`,
        { headers: ghHeaders(env) }
      );
      const data = await ghRes.json();
      if (!ghRes.ok) return jsonResponse({ error: data.message || "Failed to fetch runs" }, ghRes.status, request, env);
      const runs = (data.workflow_runs || []).map((r) => ({
        id: r.id, run_number: r.run_number, name: r.name, status: r.status,
        conclusion: r.conclusion, created_at: r.created_at, updated_at: r.updated_at,
        html_url: r.html_url, event: r.event,
      }));
      return jsonResponse({ runs }, 200, request, env);
    }

    const artMatch = path.match(/^\/api\/runs\/(\d+)\/artifacts$/);
    if (artMatch && request.method === "GET") {
      const ghRes = await fetch(
        `https://api.github.com/repos/${owner}/${repo}/actions/runs/${artMatch[1]}/artifacts`,
        { headers: ghHeaders(env) }
      );
      const data = await ghRes.json();
      if (!ghRes.ok) return jsonResponse({ error: data.message || "Failed to fetch artifacts" }, ghRes.status, request, env);
      const artifacts = (data.artifacts || []).map((a) => ({
        id: a.id, name: a.name, size_in_bytes: a.size_in_bytes, expired: a.expired,
        created_at: a.created_at, expires_at: a.expires_at,
      }));
      return jsonResponse({ artifacts }, 200, request, env);
    }

    const dlMatch = path.match(/^\/api\/artifacts\/(\d+)\/zip$/);
    if (dlMatch && request.method === "GET") {
      const ghRes = await fetch(
        `https://api.github.com/repos/${owner}/${repo}/actions/artifacts/${dlMatch[1]}/zip`,
        { headers: ghHeaders(env), redirect: "follow" }
      );
      if (!ghRes.ok) return jsonResponse({ error: `Artifact download failed (${ghRes.status})` }, ghRes.status, request, env);
      return new Response(ghRes.body, {
        status: 200,
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition": `attachment; filename="finance-video-${dlMatch[1]}.zip"`,
          ...corsHeaders(request, env),
        },
      });
    }

    if (path === "/api/history" && request.method === "GET") {
      const ghRes = await fetch(
        `https://api.github.com/repos/${owner}/${repo}/contents/history.json`,
        { headers: { ...ghHeaders(env), Accept: "application/vnd.github.raw+json" } }
      );
      if (ghRes.status === 404) return jsonResponse({ history: [] }, 200, request, env);
      if (!ghRes.ok) return jsonResponse({ error: `Could not read history.json (${ghRes.status})` }, ghRes.status, request, env);
      const history = await ghRes.json();
      return jsonResponse({ history: Array.isArray(history) ? history : [] }, 200, request, env);
    }

    return jsonResponse({ error: "Not found" }, 404, request, env);
  },
};
