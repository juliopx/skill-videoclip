/* Progress viewer for the music video (videoclip skill). No dependencies. */
(function () {
  "use strict";

  // ------------------------------------------------------------------ constants

  var POLL_INTERVAL_MS = 10000;
  var NEW_MINUTES = 20;
  var NO_FOLLOW_SECONDS = 3.5;       // after touching the track, we do not drag it to the playhead
  var CLIP_MAX_DRIFT = 0.25;         // s of drift tolerated between clip and song
  var CLIP_FINE_DRIFT = 0.02;        // s from which the drift is corrected with the playback rate
  // Continuous edit (one video for the whole song): it runs at rate 1 and is only corrected when needed.
  var CONT_JUMP = 0.15;              // larger |drift|: seek to the instant (one jump)
  var CONT_ADJUST = 0.045;           // larger |drift|: adjust the rate (0.97 or 1.03)
  var CONT_ADJUST_END = 0.01;        // and go back to rate 1 when it drops below this
  var CONT_RATE_MAX = 0.05;
  var CONT_JUMP_LEAD = 0.08;         // s added to the target of a jump while playing
  var SEEN_KEY = "videoclip-viewer-seen";
  var DEMO_MODE = /[?&]demo=1\b/.test(location.search);
  var NOTES_OPEN = /[?&]notes=1\b/.test(location.search);   // opens the notes panel in the lightbox
  var SIDE_PANEL_WIDTH = 900;
  var WHO_NAMES = { man: "He", woman: "She", both: "Both", unsure: "Unsure" };
  var CATEGORY_NAMES = {
    characters: "Characters", environments: "Environments", objects: "Objects", boards: "Boards", other: "Other",
  };
  /* Concept categories in the order of plan/project.json (the server adds "boards" and "other"). */
  function categoryOrder() {
    var list = (data && data.project && data.project.categories) || [];
    list.forEach(function (c) { CATEGORY_NAMES[c.id] = c.name || c.id; });
    return list.length ? list.map(function (c) { return c.id; }) : ["characters", "environments", "objects", "other", "boards"];
  }
  var SHOT_STATUSES = {
    no_frame: "No frame",
    frame_candidate: "Frame candidate",
    frame_chosen: "Frame chosen",
    clip_candidate: "Clip candidate",
    clip_chosen: "Clip chosen",
  };
  var VERDICT_NAMES = { ok: "OK", change: "Change" };
  var NOTE_STATE_NAMES = { waiting: "waiting", answered: "answered", handled: "handled" };
  var PHASE_STATUSES = { done: "Done", in_progress: "In progress", pending: "Pending" };

  // ------------------------------------------------------------------ utilities

  function $(id) { return document.getElementById(id); }

  function esc(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function urlPath(path) { return path.split("/").map(encodeURIComponent).join("/"); }
  function original(item) { return "/f/" + urlPath(item.path); }
  function thumb(item, width) { return "/m/" + urlPath(item.path) + "?w=" + width + "&v=" + (item.mtime || 0); }

  function srcset(item, widths) {
    var cap = item.w || 99999;
    var used = widths.filter(function (w, i) { return w <= cap || i === 0; });
    return used.map(function (w) { return thumb(item, w) + " " + w + "w"; }).join(", ");
  }

  function imgHtml(item, widths, sizes, alt, extra) {
    var dimensions = item.w && item.h ? ' width="' + item.w + '" height="' + item.h + '"' : "";
    return '<img loading="lazy" decoding="async" src="' + esc(thumb(item, widths[Math.min(1, widths.length - 1)])) +
      '" srcset="' + esc(srcset(item, widths)) + '" sizes="' + sizes + '" alt="' + esc(alt || "") + '"' +
      dimensions + (extra || "") + ">";
  }

  /* Video facade: a thumbnail with a play button; the <video> is only created when it is tapped.
     Loads less over 4G and the poster looks the same in every browser. */
  function videoHtml(item, widths, sizes, label, muted) {
    return '<button type="button" class="video-facade" data-video="' + esc(original(item)) + '"' +
      (muted ? ' data-muted="1"' : "") + ' data-poster="' + esc(thumb(item, widths[widths.length - 1])) +
      '" aria-label="Play ' + esc(label) + '">' + imgHtml(item, widths, sizes, "") +
      '<span class="video-play" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg></span>' +
      (item.duration ? '<span class="video-duration tc">' + secondsText(item.duration) + "</span>" : "") + "</button>";
  }

  function activateVideo(button) {
    var video = document.createElement("video");
    video.controls = true;
    video.playsInline = true;
    video.setAttribute("playsinline", "");
    video.preload = "auto";
    video.poster = button.dataset.poster;
    video.muted = !!button.dataset.muted;
    video.src = button.dataset.video;
    video.className = "video-active";
    button.replaceWith(video);
    var pr = video.play();
    if (pr && pr.catch) pr.catch(function () {});
    video.focus({ preventScroll: true });
  }

  function tc(seconds) {
    var s = Math.max(0, seconds || 0);
    var m = Math.floor(s / 60);
    var rest = s - m * 60;
    var whole = Math.floor(rest);
    var tenth = Math.floor((rest - whole) * 10);
    return (m < 10 ? "0" : "") + m + ":" + (whole < 10 ? "0" : "") + whole + "." + tenth;
  }

  function secondsText(s) { return (Math.round(s * 10) / 10).toString() + " s"; }

  function megabytes(bytes) {
    if (!bytes) return "";
    return bytes > 1048576 ? (bytes / 1048576).toFixed(1) + " MB" : Math.round(bytes / 1024) + " KB";
  }

  function timeAgo(epochSec) {
    if (!epochSec) return "";
    var diff = Math.max(0, Date.now() / 1000 - epochSec);
    if (diff < 45) return "a few seconds ago";
    if (diff < 3600) return Math.max(1, Math.round(diff / 60)) + " min ago";
    if (diff < 86400) {
      var h = Math.floor(diff / 3600), m = Math.round((diff % 3600) / 60);
      return h + " h" + (m ? " " + m + " min" : "") + " ago";
    }
    var date = new Date(epochSec * 1000);
    return "on " + date.toLocaleDateString("en", { day: "numeric", month: "long" }) + " at " +
      date.toLocaleTimeString("en", { hour: "2-digit", minute: "2-digit" });
  }

  function shortDate(epochSec) {
    var date = new Date(epochSec * 1000);
    var today = new Date();
    var time = date.toLocaleTimeString("en", { hour: "2-digit", minute: "2-digit" });
    if (date.toDateString() === today.toDateString()) return "today, " + time;
    return date.toLocaleDateString("en", { day: "numeric", month: "short" }) + ", " + time;
  }

  /* 1 -> "1st", 2 -> "2nd", 11 -> "11th", 23 -> "23rd". */
  function ordinal(n) {
    var tens = n % 100, units = n % 10;
    var suffix = tens >= 11 && tens <= 13 ? "th" : units === 1 ? "st" : units === 2 ? "nd" : units === 3 ? "rd" : "th";
    return n + suffix;
  }

  function humanize(name) {
    var base = name.replace(/\.[a-z0-9]+$/i, "");
    var parts = base.split("__");
    var text = parts[0].replace(/[_-]+/g, " ").trim();
    return { text: text.charAt(0).toUpperCase() + text.slice(1), seed: parts[1] || "" };
  }

  function signature(value) { return JSON.stringify(value); }

  // Closing the lightbox uses history.back(): it must not move the page scroll.
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";

  // ------------------------------------------------------------------ "new"

  var seen = (function () {
    try { return JSON.parse(localStorage.getItem(SEEN_KEY)) || null; } catch (e) { return null; }
  })();
  var firstVisit = seen === null;
  if (firstVisit) seen = {};

  function isNew(path) {
    var now = Date.now();
    if (!(path in seen)) seen[path] = firstVisit ? 0 : now;
    var seenAt = seen[path];
    return seenAt > 0 && now - seenAt < NEW_MINUTES * 60000;
  }

  function saveSeen() {
    firstVisit = false;
    try { localStorage.setItem(SEEN_KEY, JSON.stringify(seen)); } catch (e) { /* private mode */ }
  }

  function newBadge(path) { return isNew(path) ? '<span class="new">New</span>' : ""; }

  // ------------------------------------------------------------------ keyed reconciliation

  /* Updates the children of `container` without touching the ones that did not change: playing
     videos are not cut and the scroll is not lost. Every element carries data-key and data-sig. */
  function reconcile(container, items, keyOf, sigOf, build) {
    var existing = {};
    Array.prototype.forEach.call(container.children, function (el) { existing[el.dataset.key] = el; });
    var reference = container.firstElementChild;
    var used = {};
    items.forEach(function (item) {
      var key = keyOf(item);
      var sig = sigOf(item);
      var el = existing[key];
      if (!el || el.dataset.sig !== sig) {
        var fresh = build(item);
        fresh.dataset.key = key;
        fresh.dataset.sig = sig;
        if (el) { container.replaceChild(fresh, el); }
        el = fresh;
      }
      used[key] = true;
      if (el !== reference) container.insertBefore(el, reference);
      else reference = reference.nextElementSibling;
    });
    Object.keys(existing).forEach(function (key) {
      if (!used[key] && existing[key].parentNode === container) container.removeChild(existing[key]);
    });
  }

  function element(html) {
    var t = document.createElement("template");
    t.innerHTML = html.trim();
    return t.content.firstElementChild;
  }

  /* Keeps the visual position when content above changes (Safari does not anchor the scroll). */
  function keepScroll(change) {
    var anchor = null, before = 0;
    var y = (parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 60) + 4;
    var candidate = document.elementFromPoint(window.innerWidth / 2, y);
    while (candidate && candidate !== document.body) {
      if (candidate.dataset && candidate.dataset.key) { anchor = candidate; break; }
      if (candidate.classList && candidate.classList.contains("section")) { anchor = candidate; break; }
      candidate = candidate.parentElement;
    }
    if (anchor) before = anchor.getBoundingClientRect().top;
    change();
    if (anchor && anchor.isConnected) {
      var diff = anchor.getBoundingClientRect().top - before;
      if (Math.abs(diff) > 1) window.scrollBy(0, diff);
    }
  }

  // ------------------------------------------------------------------ global state

  var data = null;
  var statusEtag = null;
  var sigs = {};

  function shots() { return data && data.storyboard ? data.storyboard.shots : []; }
  function song() { return data ? data.song : null; }

  // ------------------------------------------------------------------ header

  function phaseIcon(status) {
    if (status === "done") {
      return '<svg viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="8" fill="#b5aa96"/><path d="M5 9.2l2.6 2.6L13 6.4" fill="none" stroke="#0d0b09" stroke-width="1.8"/></svg>';
    }
    if (status === "in_progress") {
      return '<svg viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="7.5" fill="none" stroke="#c8a25a" stroke-width="1.5"/><path d="M9 1.5a7.5 7.5 0 0 1 0 15z" fill="#c8a25a"/></svg>';
    }
    return '<svg viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="7.5" fill="none" stroke="#8f8573" stroke-width="1.5" stroke-dasharray="2.4 2.4"/></svg>';
  }

  function paintHeader() {
    var e = data.status || {};
    var title = (e.title || ((data.project && data.project.title) || "Music video") + " — music video").split(/\s+[—–-]\s+/);
    $("main-title").textContent = title[0];
    var short = (data.project && data.project.title) || title[0];
    if ($("nav-title")) $("nav-title").textContent = short;
    if ($("slate-title")) $("slate-title").textContent = short;
    document.title = short + " · production notebook";
    $("title-sub").textContent = title.slice(1).join(" — ");
    $("now").textContent = e.now || "No news written yet.";
    paintUpdated();

    var phases = e.phases || [];
    var sig = signature(phases);
    if (sigs.phases !== sig) {
      sigs.phases = sig;
      $("phases").innerHTML = phases.map(function (phase, i) {
        var status = PHASE_STATUSES[phase.status] ? phase.status : "pending";
        // "section/phase-" + slug: the server accepts section slugs of up to 40 characters.
        return '<li class="phase phase--' + status + '"><span class="phase-mark">' + phaseIcon(status) + "</span>" +
          '<p class="phase-name">' + esc(phase.name) + "</p>" +
          '<p class="phase-status">' + PHASE_STATUSES[status] + "</p>" +
          (phase.note ? '<p class="phase-note">' + esc(phase.note) + "</p>" : "") +
          '<p class="phase-notes">' + noteButton({ key: "section/phase-" + slug(phase.id || String(i + 1)).slice(0, 34),
            code: "Phase", title: phase.name }) + "</p></li>";
      }).join("");
    }
  }

  function paintUpdated() {
    if (!data) return;
    var e = data.status || {};
    var parts = [];
    var written = e.updated ? Date.parse(e.updated) / 1000 : 0;
    if (written) parts.push("Status written <b>" + timeAgo(written) + "</b>");
    if (data.last_file) parts.push("latest file <b>" + timeAgo(data.last_file) + "</b>");
    $("updated").innerHTML = parts.join(" · ");
  }

  function paintNav() {
    var c = data.counters;
    var counts = {
      concepts: c.concepts || "",
      experiments: c.experiments || "",
      storyboard: c.shots ? c.with_frame + "/" + c.shots : "",
      edit: c.edits || "",
      log: c.log || "",
    };
    Object.keys(counts).forEach(function (k) {
      var el = document.querySelector('[data-count="' + k + '"]');
      if (el) el.textContent = counts[k];
    });
  }

  // ------------------------------------------------------------------ song: timeline

  var audio = $("audio");
  var track = $("track");
  var canvas = $("track-canvas");
  var pxPerSecond = 30;
  var verseIndex = -2, shotIndex = -2, sectionIndex = -2;
  var lastTrackTouch = 0;
  var verseBlocks = [], shotBlocks = [], sectionBlocks = [], overviewBlocks = [];

  function duration() { return (song() && song().duration) || 60; }

  function computeScale() {
    return window.innerWidth >= 1000 ? 26 : 30;
  }

  function paintSong() {
    var c = song();
    if (!c) return;
    if (c.audio && audio.dataset.src !== c.audio) {
      audio.dataset.src = c.audio;
      audio.src = "/f/" + urlPath(c.audio) + "?v=" + c.audio_mtime;
      $("play-button").disabled = false;
    }
    if (!c.audio) {
      $("play-button").disabled = true;
      $("info-song").textContent = "Missing " + (c.expected_audio || "the song audio");
    } else {
      $("info-song").textContent = tc(c.duration).slice(0, 5) + " · " +
        (c.bar && c.bar.bpm ? String(c.bar.bpm) + " BPM · " : "") + c.verses.length + (c.verses.length === 1 ? " line" : " lines");
    }
    $("time-total").textContent = "/ " + tc(c.duration);
    $("demo-notice").hidden = !DEMO_MODE;

    var sig = signature([c.verses.length, c.sections, shots().map(function (p) {
      var m = shotMedia(p);
      return [p.id, p.start, p.end, m && m.item.path, m && m.item.mtime];
    }), computeScale()]);
    if (sigs.track !== sig) {
      sigs.track = sig;
      pxPerSecond = computeScale();
      buildTrack();
      buildOverview();
      verseIndex = shotIndex = sectionIndex = -2;
    }
    updateTime(true);
  }

  function buildTrack() {
    var c = song();
    var width = Math.ceil(duration() * pxPerSecond);
    var px = function (t) { return (t * pxPerSecond).toFixed(1) + "px"; };
    var html = ['<div class="ruler" aria-hidden="true">'];
    for (var s = 0; s <= duration(); s += 10) {
      html.push('<span class="ruler-sec tc" style="left:' + px(s) + '">' + tc(s).slice(0, 5) + "</span>");
    }
    var n = 0;
    for (var t = c.bar ? c.bar.start : duration(); c.bar && c.bar.duration > 0 && t < duration(); t += c.bar.duration, n++) {
      html.push('<span class="ruler-bar' + (n % 4 === 0 ? " strong" : "") + '" style="left:' + px(t) + '"></span>');
    }
    (c.markers || []).forEach(function (m) {
      html.push('<span class="ruler-mark" style="left:' + px(m.t) + '" title="' + esc(m.text) + " · " + tc(m.t) + '"></span>');
    });
    html.push("</div>");

    html.push('<div class="row row-sections">');
    c.sections.forEach(function (sec, i) {
      html.push('<button type="button" class="section-block" data-goto="' + sec.start + '" data-section="' + i + '" style="left:' +
        px(sec.start) + ";width:" + px(sec.end - sec.start) + '" title="' + esc(sec.name) + " · " + tc(sec.start) + '">' +
        esc(sec.name) + "</button>");
    });
    html.push("</div>");

    html.push('<div class="row row-verses">');
    c.verses.forEach(function (v, i) {
      html.push('<button type="button" class="verse-block who-' + esc(v.who) + '" data-goto="' + v.start + '" data-verse="' + i +
        '" style="left:' + px(v.start) + ";width:" + px(v.end - v.start) + '" aria-label="' + esc(v.text) + ", " +
        esc(WHO_NAMES[v.who] || v.who) + ", " + tc(v.start) + '">' + esc(v.text) + "</button>");
    });
    html.push("</div>");

    var list = shots();
    if (list.length) {
      html.push('<div class="row row-shots">');
      list.forEach(function (p, i) {
        var media = shotMedia(p);
        var start = Number(p.start) || 0, end = Number(p.end) || start;
        var content = media
          ? '<img loading="lazy" decoding="async" alt="" src="' + esc(thumb(media.poster, 320)) + '">'
          : "";
        html.push('<button type="button" class="shot-block' + (media ? "" : " no-image") + '" data-goto="' + start +
          '" data-shot="' + i + '" style="left:' + px(start) + ";width:" + px(Math.max(0.2, end - start)) +
          '" aria-label="Shot ' + esc(p.id) + ", " + esc(p.title || "") + ", " + tc(start) + '">' + content +
          '<span class="shot-block-id">' + esc(p.id) + "</span></button>");
      });
      html.push("</div>");
    }
    html.push('<div class="track-playhead" id="track-playhead" aria-hidden="true"></div>');
    canvas.innerHTML = html.join("");
    canvas.style.width = width + "px";
    canvas.classList.toggle("with-shots", list.length > 0);
    verseBlocks = canvas.querySelectorAll(".verse-block");
    shotBlocks = canvas.querySelectorAll(".shot-block");
    sectionBlocks = canvas.querySelectorAll(".section-block");
  }

  function buildOverview() {
    var c = song();
    var pct = function (t) { return (t / duration() * 100).toFixed(3) + "%"; };
    var html = [];
    c.sections.forEach(function (sec) {
      html.push('<span class="overview-section" style="left:' + pct(sec.start) + ";width:" + pct(sec.end - sec.start) + '"></span>');
    });
    c.verses.forEach(function (v) {
      html.push('<span class="overview-verse verse-block who-' + esc(v.who) + '" style="left:' + pct(v.start) +
        ";width:" + pct(v.end - v.start) + ';opacity:.9"></span>');
    });
    shots().forEach(function (p) {
      html.push('<span class="overview-shot" style="left:' + pct(Number(p.start) || 0) + '"></span>');
    });
    (c.markers || []).forEach(function (m) { html.push('<span class="overview-mark" style="left:' + pct(m.t) + '"></span>'); });
    $("overview-canvas").innerHTML = html.join("");
    overviewBlocks = $("overview-canvas").querySelectorAll(".overview-section");
  }

  function findSpan(list, t, startOf, endOf) {
    for (var i = 0; i < list.length; i++) {
      if (t >= startOf(list[i]) && t < endOf(list[i])) return i;
    }
    return -1;
  }

  function shotAt(t) {
    var list = shots();
    var found = -1;
    for (var i = 0; i < list.length; i++) {
      if ((Number(list[i].start) || 0) <= t) found = i; else break;
    }
    return found;
  }

  /* The media that stands for a shot: chosen clip, first clip, chosen frame or first frame. */
  function shotMedia(p) {
    var clip = p.chosen_clip || (p.clips && p.clips[0]);
    var still = p.chosen_frame || (p.frames && p.frames[0]);
    if (clip) return { type: "video", item: clip, poster: still || clip };
    if (still) return { type: "image", item: still, poster: still };
    return null;
  }

  function updateTime(force) {
    var c = song();
    if (!c) return;
    var t = audio.currentTime || 0;
    var x = t * pxPerSecond;
    var playhead = $("track-playhead");
    if (playhead) playhead.style.transform = "translateX(" + x.toFixed(1) + "px)";
    var fraction = Math.min(1, t / duration());
    $("overview-playhead").style.transform = "translateX(" + ($("overview").clientWidth * fraction).toFixed(1) + "px)";
    $("mini-progress").style.transform = "scaleX(" + fraction.toFixed(4) + ")";
    var overview = $("overview");
    overview.setAttribute("aria-valuenow", Math.round(t));
    overview.setAttribute("aria-valuetext", tc(t));
    $("current-time").textContent = tc(t);
    $("slate-tc").textContent = tc(t);
    $("mini-tc").textContent = tc(t);

    if (!audio.paused && performance.now() - lastTrackTouch > NO_FOLLOW_SECONDS * 1000) {
      var target = x - track.clientWidth * 0.35;
      if (Math.abs(track.scrollLeft - target) > 2) track.scrollLeft = target;
    }

    var iSec = findSpan(c.sections, t, function (s) { return s.start; }, function (s, i) { return s.end; });
    if (iSec < 0) { // between sections: the previous one keeps playing
      for (var k = c.sections.length - 1; k >= 0; k--) { if (c.sections[k].start <= t) { iSec = k; break; } }
    }
    if (iSec !== sectionIndex || force) {
      if (sectionBlocks[sectionIndex]) sectionBlocks[sectionIndex].classList.remove("active");
      if (overviewBlocks[sectionIndex]) overviewBlocks[sectionIndex].classList.remove("active");
      sectionIndex = iSec;
      if (sectionBlocks[iSec]) sectionBlocks[iSec].classList.add("active");
      if (overviewBlocks[iSec]) overviewBlocks[iSec].classList.add("active");
      var name = iSec >= 0 ? c.sections[iSec].name : "";
      $("transport-section").textContent = name;
      $("slate-section").textContent = name || "—";
    }

    var iVer = findSpan(c.verses, t, function (v) { return v.start; }, function (v) { return v.end; });
    if (iVer !== verseIndex || force) {
      if (verseBlocks[verseIndex]) verseBlocks[verseIndex].classList.remove("active");
      verseIndex = iVer;
      if (verseBlocks[iVer]) verseBlocks[iVer].classList.add("active");
      paintVerse(iVer, iSec);
    }
    markWords(t);
    updateNext(t, iVer);

    var iShot = shotAt(t);
    if (iShot !== shotIndex || force) {
      if (shotBlocks[shotIndex]) shotBlocks[shotIndex].classList.remove("active");
      var previous = document.querySelector(".shot.active");
      if (previous) previous.classList.remove("active");
      shotIndex = iShot;
      if (shotBlocks[iShot]) shotBlocks[iShot].classList.add("active");
      if (iShot >= 0) {
        var row = document.getElementById("shot-" + shots()[iShot].id);
        if (row) row.classList.add("active");
      }
      showShot(iShot);
    }
    syncClip(t);
  }

  // ------------------------------------------------------------------ karaoke

  function paintVerse(iVer, iSec) {
    var c = song();
    var verse = $("karaoke-verse");
    var who = $("karaoke-who");
    var section = iSec >= 0 ? c.sections[iSec].name : "";
    verse.className = "karaoke-verse";
    if (iVer < 0) {
      who.textContent = section;
      verse.innerHTML = '<span class="karaoke-instrumental">Instrumental</span>';
      $("mini-verse").textContent = section ? section + " · instrumental" : "Instrumental";
      return;
    }
    var v = c.verses[iVer];
    verse.classList.add("who-" + v.who);
    who.innerHTML = esc(section) + '<span class="who who-' + esc(v.who) + '">' + esc(WHO_NAMES[v.who] || v.who) + "</span>";
    if (v.words.length) {
      verse.innerHTML = v.words.map(function (w, i) {
        return '<span class="p" data-i="' + i + '">' + esc(w[0]) + "</span>";
      }).join(" ");
    } else {
      verse.innerHTML = '<span class="p sung">' + esc(v.text) + "</span>";
    }
    $("mini-verse").textContent = v.text;
  }

  function markWords(t) {
    if (verseIndex < 0) return;
    var v = song().verses[verseIndex];
    var spans = $("karaoke-verse").querySelectorAll(".p[data-i]");
    for (var i = 0; i < spans.length; i++) {
      var sung = v.words[i] && t >= v.words[i][1];
      if (spans[i].classList.contains("sung") !== !!sung) spans[i].classList.toggle("sung", !!sung);
    }
  }

  function updateNext(t, iVer) {
    var verses = song().verses;
    var text = "";
    for (var i = 0; i < verses.length; i++) {
      if (verses[i].start > t && i !== iVer) {
        var left = verses[i].start - t;
        if (iVer >= 0 || left < 12) text = "Next: “" + verses[i].text + "”" + (iVer < 0 ? " in " + Math.ceil(left) + " s" : "");
        break;
      }
    }
    var el = $("karaoke-next");
    if (el.textContent !== text) el.textContent = text;
  }

  // ------------------------------------------------------------------ animatic

  var screenImg = $("screen-img");
  // Double buffer: two stacked <video>s. One is in front (the current shot); the other, behind and
  // unseen, preloads the cut of the NEXT shot. At the boundary they swap.
  var buffers = [
    { el: $("screen-video"), src: "", id: null },
    { el: $("screen-video-b"), src: "", id: null }
  ];
  var front = 0;         // index of the visible buffer
  var pending = null;    // { index, shot }: loading to come to the front; meanwhile the previous frame stays
  var currentMedia = null;
  var CONTINUOUS_ID = "all";
  var CONTINUOUS_SHOT = { id: CONTINUOUS_ID, start: 0 };  // the continuous edit is "a shot" that starts at 0
  var slateOnContinuous = false;  // the current shot has neither clip nor frame: the slate shows over the video
  var adjustingRate = false;

  function continuous() { return data && data.continuous_edit ? data.continuous_edit : null; }
  function versionOf(item) { return item.version || item.mtime; }

  /* Which video a shot plays: its cut (already edited to measure), else the raw clip, else nothing. */
  function shotVideo(p) {
    if (p.cut) return { type: "cut", src: original(p.cut) + "?v=" + versionOf(p.cut) };
    var clip = p.chosen_clip || (p.clips && p.clips[0]);
    if (clip) return { type: "clip", src: original(clip) + "?v=" + clip.mtime, poster: p.chosen_frame || (p.frames && p.frames[0]) };
    return null;
  }

  function loadInto(buffer, p, v) {
    var el = buffer.el;
    buffer.src = v.src;
    buffer.id = p.id;
    el.pause();
    el.playbackRate = 1;
    el.muted = true;
    el.preload = "auto";
    el.poster = ""; // no poster: a poster flashing between shots is exactly what we avoid
    el.src = v.src;
  }

  function hideVideos() {
    pending = null;
    buffers.forEach(function (b) { b.el.classList.remove("front"); b.el.pause(); });
  }

  /* Brings buffer i (with a decoded frame already) to the front and sends the other one back. */
  function swap(i) {
    var old = buffers[front].el;
    buffers[i].el.classList.add("front");
    if (i !== front) { old.classList.remove("front"); old.pause(); }
    front = i;
    pending = null;
    screenImg.hidden = true;
    $("slate").hidden = !(buffers[i].id === CONTINUOUS_ID && slateOnContinuous);
    var pr = null;
    var fresh = buffers[i].el;
    if (!audio.paused) { pr = fresh.play(); if (pr && pr.catch) pr.catch(function () {}); }
    preloadNext(shotIndex);
  }

  function ready(el) { return el.readyState >= 2 && !el.seeking; }

  /* If the pending buffer already has a frame, bring it to the front; if not, the previous one stays on screen. */
  function trySwap() {
    if (!pending) return;
    var el = buffers[pending.index].el;
    if (ready(el)) { swap(pending.index); return; }
    // No preloading by the browser (e.g. mobile): a muted play loads the first frame.
    if (el.readyState < 2 && el.paused && el.src) { var pr = el.play(); if (pr && pr.catch) pr.catch(function () {}); }
  }

  /* Puts a shot's video on screen: reuses the buffer that already has it or loads the one behind.
     Until the new one has a decoded frame, whatever was on screen stays. */
  function showVideo(p, v) {
    var visible = buffers[front].el.classList.contains("front");
    // The continuous edit reloads when a new version arrives; a per-shot cut, the next time it is loaded.
    var same = function (b) { return b.id === p.id && (p.id !== CONTINUOUS_ID || b.src === v.src); };
    if (visible && same(buffers[front]) && !pending) return; // already showing
    if (pending && same(buffers[pending.index])) { pending.shot = p; return; } // already on its way
    var index = 1 - front;
    [front, 1 - front].some(function (k) {
      if (buffers[k].id === p.id && buffers[k].src === v.src) { index = k; return true; }
      return false;
    });
    if (buffers[index].id !== p.id || buffers[index].src !== v.src) loadInto(buffers[index], p, v);
    pending = { index: index, shot: p };
    syncPending(audio.currentTime || 0);
    trySwap();
  }

  /* The buffer behind preloads the cut of the next shot, paused on the first frame. */
  function preloadNext(i) {
    var list = shots();
    if (pending || i < 0 || continuous()) return;
    var next = list[i + 1];
    var v = next && shotVideo(next);
    var behind = buffers[1 - front];
    if (!v) return;
    if (behind.id === next.id && behind.src === v.src) return;
    loadInto(behind, next, v);
  }

  function preload(p) {
    if (!p) return;
    var media = shotMedia(p);
    if (media) { var img = new Image(); img.src = thumb(media.poster, 1280); }
  }

  function showShot(i) {
    var list = shots();
    var slate = $("slate");
    var caption = $("screen-caption");
    var info = $("current-shot");
    if (!list.length) {
      currentMedia = null;
      screenImg.hidden = true;
      hideVideos();
      slate.hidden = false;
      slate.classList.remove("slate--shot");
      caption.hidden = true;
      info.hidden = true;
      $("slate-shot").textContent = "—";
      $("slate-note").textContent = "The storyboard will come once the concepts are approved. This will be the animatic: every shot in its place in the song.";
      return;
    }
    var p = list[i] || list[0];
    var media = i >= 0 ? shotMedia(p) : null;
    $("slate-shot").textContent = i >= 0 ? p.id : "—";
    slate.classList.add("slate--shot");
    $("slate-note").textContent = i >= 0 ? (p.title || "") + (p.description ? ". " + p.description : "") : "Before the first shot.";
    caption.hidden = !media;
    caption.innerHTML = i >= 0 ? esc(p.id) + " · " + esc(p.title || "") + '<span class="tc">' + tc(Number(p.start)) + "</span>" : "";

    info.hidden = i < 0;
    if (i >= 0) {
      info.innerHTML = '<p class="current-shot-label">Shot ' + esc(p.id) + " · " + esc(SHOT_STATUSES[p.status] || "") + "</p>" +
        "<h3>" + esc(p.title || "Untitled") + "</h3>" +
        (p.description ? "<p>" + esc(p.description) + "</p>" : "") +
        (p.camera ? '<p class="camera">Camera: ' + esc(p.camera) + "</p>" : "");
    }

    var ce = continuous();
    var v = i >= 0 ? shotVideo(p) : null;
    if (ce) {
      // One video for the whole song: nothing switches elements at the shot boundaries.
      currentMedia = { shot: CONTINUOUS_SHOT, type: "video" };
      slateOnContinuous = !media;
      showVideo(CONTINUOUS_SHOT, { src: original(ce) + "?v=" + versionOf(ce) });
      if (buffers[front].id === CONTINUOUS_ID && buffers[front].el.classList.contains("front")) {
        screenImg.hidden = true;
        slate.hidden = !slateOnContinuous;
      }
      return;
    }
    if (v) {
      currentMedia = { shot: p, type: "video" };
      showVideo(p, v);
    } else if (!media) {
      currentMedia = null;
      screenImg.hidden = true;
      hideVideos();
      slate.hidden = false;
    } else {
      slate.hidden = true;
      hideVideos();
      var url = thumb(media.item, 1280);
      if (screenImg.getAttribute("src") !== url) screenImg.src = url;
      screenImg.hidden = false;
      currentMedia = { shot: p, type: "image" };
    }
    preloadNext(i);
    preload(list[i + 1]);
  }

  /* The pending buffer is already placed where it belongs, so that it needs no seek when it comes to the front. */
  function syncPending(t) {
    if (!pending) return;
    var el = buffers[pending.index].el;
    var target = Math.max(0, t - (Number(pending.shot.start) || 0));
    var threshold = pending.shot.id === CONTINUOUS_ID ? 0.1 : CLIP_MAX_DRIFT;
    if (el.readyState >= 1 && !el.seeking && Math.abs(el.currentTime - target) > threshold) {
      try { el.currentTime = target; } catch (e) { /* no metadata yet */ }
    }
  }

  function syncClip(t) {
    if (pending) {
      if (!currentMedia || pending.shot.id !== currentMedia.shot.id) pending = null;
      else { syncPending(t); trySwap(); }
    }
    if (!currentMedia || currentMedia.type !== "video" || pending) {
      if (audio.paused) buffers[front].el.pause();
      return; // while the new one loads, the previous one stays on screen as it is
    }
    var video = buffers[front].el;
    var target = t - (Number(currentMedia.shot.start) || 0);
    var dur = video.duration;
    if (dur && target >= dur - 0.05) {
      if (!video.paused) video.pause();
      return; // it stays on the last frame
    }
    if (currentMedia.shot.id === CONTINUOUS_ID) { syncContinuous(video, target); return; }
    var drift = video.currentTime - target;
    if (video.readyState >= 1 && Math.abs(drift) > CLIP_MAX_DRIFT) {
      try { video.currentTime = Math.max(0, target); } catch (e) { /* no metadata yet */ }
      drift = 0;
    }
    // Small drift: recovered by speeding up or slowing down the (muted) video a little, without jumps.
    var rate = Math.abs(drift) > CLIP_FINE_DRIFT ? Math.max(0.7, Math.min(1.4, 1 - drift * 2.5)) : 1;
    if (video.playbackRate !== rate) video.playbackRate = rate;
    if (audio.paused) { if (!video.paused) video.pause(); }
    else if (video.paused) { var pr = video.play(); if (pr && pr.catch) pr.catch(function () {}); }
  }

  /* The continuous edit runs freely at rate 1. It is only corrected when needed: a jump if the drift exceeds 0.3 s;
     between 0.05 and 0.3 s, a rate between 0.95 and 1.05 until it drops below 0.02 s. When paused, one exact jump. */
  var lastContinuousJump = 0;
  function syncContinuous(video, target) {
    if (video.readyState < 1) return;
    var drift = video.currentTime - target;  // > 0: the video is ahead
    if (audio.paused) {
      if (!video.paused) video.pause();
      if (video.playbackRate !== 1) video.playbackRate = 1;
      adjustingRate = false;
      if (!video.seeking && Math.abs(drift) > 0.02) { try { video.currentTime = target; } catch (e) { /* no metadata */ } }
      return;
    }
    var now = performance.now();
    if (!video.seeking && Math.abs(drift) > CONT_JUMP && now - lastContinuousJump > 1000) {
      // Aim a little ahead: what the jump itself takes while the song keeps playing.
      try { video.currentTime = target + CONT_JUMP_LEAD; } catch (e) { /* no metadata */ }
      lastContinuousJump = now;
      adjustingRate = false;
      drift = 0;
    }
    if (Math.abs(drift) > CONT_ADJUST) adjustingRate = true;
    else if (Math.abs(drift) < CONT_ADJUST_END) adjustingRate = false;
    // A fixed rate while correcting (not a different one every frame): only two changes per correction.
    var rate = adjustingRate ? (drift > 0 ? 1 - CONT_RATE_MAX : 1 + CONT_RATE_MAX) : 1;
    if (video.playbackRate !== rate) video.playbackRate = rate;
    if (video.paused) { var pr = video.play(); if (pr && pr.catch) pr.catch(function () {}); }
  }

  buffers.forEach(function (b, i) {
    ["loadeddata", "canplay", "seeked"].forEach(function (name) {
      b.el.addEventListener(name, function () { if (pending && pending.index === i) trySwap(); });
    });
  });

  // ------------------------------------------------------------------ transport

  var loop = 0;
  function frame() {
    updateTime(false);
    loop = audio.paused ? 0 : requestAnimationFrame(frame);
  }

  function seek(t, play) {
    audio.currentTime = Math.max(0, Math.min(duration() - 0.05, t));
    updateTime(false);
    if (play && audio.paused) toggle();
  }

  function toggle() {
    if (audio.paused) {
      var pr = audio.play();
      if (pr && pr.catch) pr.catch(function () {});
    } else {
      audio.pause();
    }
  }

  function playbackState() {
    var playing = !audio.paused;
    document.body.classList.toggle("playing", playing);
    $("play-button").setAttribute("aria-label", playing ? "Pause" : "Play");
    $("mini-play").setAttribute("aria-label", playing ? "Pause" : "Play");
    if (playing && !loop) loop = requestAnimationFrame(frame);
    updateMini();
    updateTime(false);
  }

  $("play-button").addEventListener("click", toggle);
  $("mini-play").addEventListener("click", toggle);
  audio.addEventListener("play", playbackState);
  audio.addEventListener("pause", playbackState);
  audio.addEventListener("ended", playbackState);
  audio.addEventListener("seeked", function () { updateTime(false); });
  audio.addEventListener("timeupdate", function () { if (audio.paused) updateTime(false); });

  canvas.addEventListener("click", function (ev) {
    var target = ev.target.closest("[data-goto]");
    if (target) { seek(parseFloat(target.dataset.goto)); return; }
    var box = canvas.getBoundingClientRect();
    seek((ev.clientX - box.left) / pxPerSecond);
  });
  ["pointerdown", "wheel", "touchstart"].forEach(function (type) {
    track.addEventListener(type, function () { lastTrackTouch = performance.now(); }, { passive: true });
  });

  (function overviewDrag() {
    var overview = $("overview");
    var dragging = false;
    function position(ev) {
      var box = overview.getBoundingClientRect();
      seek(Math.max(0, Math.min(1, (ev.clientX - box.left) / box.width)) * duration());
      centerTrack();
    }
    overview.addEventListener("pointerdown", function (ev) {
      dragging = true; overview.setPointerCapture(ev.pointerId); position(ev);
    });
    overview.addEventListener("pointermove", function (ev) { if (dragging) position(ev); });
    overview.addEventListener("pointerup", function () { dragging = false; });
    overview.addEventListener("pointercancel", function () { dragging = false; });
    overview.addEventListener("keydown", function (ev) {
      var steps = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5, PageUp: 20, PageDown: -20 };
      if (ev.key in steps) { ev.preventDefault(); seek(audio.currentTime + steps[ev.key]); centerTrack(); }
      else if (ev.key === "Home") { ev.preventDefault(); seek(0); centerTrack(); }
      else if (ev.key === "End") { ev.preventDefault(); seek(duration()); centerTrack(); }
      else if (ev.key === " " || ev.key === "Enter") { ev.preventDefault(); toggle(); }
    });
  })();

  function centerTrack() {
    lastTrackTouch = 0;
    track.scrollLeft = audio.currentTime * pxPerSecond - track.clientWidth * 0.35;
  }

  document.addEventListener("keydown", function (ev) {
    if (!$("lightbox").hidden || ev.target.closest("input, textarea, button, a, [role=slider], video")) return;
    if (ev.key === " " || ev.key === "k") { ev.preventDefault(); toggle(); }
  });

  // animatic fullscreen (button, F key, double click); inside it, a tap on the picture plays or pauses
  (function () {
    var box = $("screen"), button = $("screen-fullscreen");
    var request = box.requestFullscreen || box.webkitRequestFullscreen;
    function native() { return (document.fullscreenElement || document.webkitFullscreenElement) === box; }
    function active() { return box.classList.contains("is-fullscreen"); }
    function paint(on) {
      box.classList.toggle("is-fullscreen", on);
      button.setAttribute("aria-label", on ? "Exit fullscreen" : "Fullscreen");
    }
    function exit() {
      if (native()) { (document.exitFullscreen || document.webkitExitFullscreen).call(document); return; }
      box.classList.remove("is-fullscreen--window"); document.documentElement.style.overflow = ""; paint(false);
    }
    function enter() {
      function fillWindow() { box.classList.add("is-fullscreen--window"); document.documentElement.style.overflow = "hidden"; paint(true); }
      if (!request) { fillWindow(); return; }
      try {
        var r = request.call(box);
        if (r && r.catch) r.catch(fillWindow);
      } catch (e) { fillWindow(); }
      // some browsers (embedded views) neither enter nor report: if nothing happened within half a second, fill the window
      setTimeout(function () { if (!native() && !active()) fillWindow(); }, 500);
    }
    function toggleFullscreen() { if (active()) exit(); else enter(); }
    ["fullscreenchange", "webkitfullscreenchange"].forEach(function (n) {
      document.addEventListener(n, function () { if (!box.classList.contains("is-fullscreen--window")) paint(native()); });
    });
    button.addEventListener("click", function (ev) { ev.stopPropagation(); toggleFullscreen(); button.blur(); });
    box.addEventListener("dblclick", function (ev) { if (!ev.target.closest("button")) toggleFullscreen(); });
    box.addEventListener("click", function (ev) { if (active() && !ev.target.closest("button") && ev.detail === 1) toggle(); });
    document.addEventListener("keydown", function (ev) {
      if (!$("lightbox").hidden || ev.target.closest("input, textarea, [role=slider]")) return;
      if (ev.key === "f" || ev.key === "F") { ev.preventDefault(); toggleFullscreen(); }
      else if (ev.key === "Escape" && box.classList.contains("is-fullscreen--window")) exit();
    });
  })();

  // mini player when the song is out of view
  var songVisible = true;
  function updateMini() {
    var started = !audio.paused || audio.currentTime > 0.5;
    $("mini").hidden = songVisible || !started || !$("lightbox").hidden;
  }
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      songVisible = entries[0].isIntersecting;
      updateMini();
    }, { rootMargin: "-80px 0px -40% 0px" }).observe($("song"));
  }

  // ------------------------------------------------------------------ concepts

  var conceptsLightboxList = [];

  function versionTitle(version, total) {
    if (total <= 1) return "";
    return version.revision > 1 ? ordinal(version.revision) + " version" : "1st version";
  }

  function paintConcepts() {
    var groups = data.concepts || {};
    var c = data.counters;
    $("info-concepts").textContent = c.concepts ? c.concepts + " concepts · " + c.concept_images + " images" : "";
    conceptsLightboxList = [];
    var order = categoryOrder();
    order.forEach(function (cat) {
      (groups[cat] || []).forEach(function (concept) {
        concept.versions.forEach(function (v, iv) {
          v.files.forEach(function (a) {
            conceptsLightboxList.push({
              item: a, title: concept.title, code: concept.base.split("-")[0].toUpperCase(),
              meta: [versionTitle(v, concept.versions.length), a.seed ? "seed " + a.seed : "",
                a.w ? a.w + " × " + a.h : "", megabytes(a.bytes)].filter(Boolean).join(" · "),
              prompt: v.prompt, previous: iv > 0,
            });
          });
        });
      });
    });

    var body = $("concepts-body");
    var visibleGroups = order.filter(function (cat) { return (groups[cat] || []).length; });
    if (!visibleGroups.length) {
      body.innerHTML = '<p class="empty">No concepts yet.<small>They will show up here as soon as they are generated in shots/concepts/.</small></p>';
      sigs.concepts = "";
      return;
    }
    if (body.querySelector(".empty")) body.innerHTML = "";
    reconcile(body, visibleGroups, function (cat) { return "g-" + cat; },
      function (cat) { return signature(groups[cat].map(function (x) { return x.base; })); },
      function (cat) {
        var g = element('<div class="group"><div class="group-head"><h3 class="group-title">' + esc(CATEGORY_NAMES[cat] || cat) +
          '</h3><span class="group-count"></span></div><div class="grid' + (cat === "environments" ? " grid--wide" : "") + '"></div></div>');
        return g;
      });
    visibleGroups.forEach(function (cat) {
      var g = body.querySelector('[data-key="g-' + cat + '"]');
      g.querySelector(".group-count").textContent = groups[cat].length;
      reconcile(g.querySelector(".grid"), groups[cat], function (x) { return "c-" + x.base; },
        function (x) {
          return signature([x.title, x.versions.map(function (v) { return v.files.map(function (a) { return [a.path, a.mtime, isNew(a.path)]; }); })]);
        }, buildConcept);
    });
  }

  function buildConcept(concept) {
    var main = concept.versions[0];
    var a = main.files[0];
    var rest = [];
    concept.versions.forEach(function (v, iv) {
      v.files.forEach(function (file, ia) {
        if (iv === 0 && ia === 0) return;
        rest.push({ item: file, previous: iv > 0, label: iv > 0 ? (v.revision > 1 ? ordinal(v.revision) : "Previous") : "Seed " + file.seed });
      });
    });
    var fresh = concept.versions.some(function (v) { return v.files.some(function (x) { return isNew(x.path); }); });
    var aspect = a.w && a.h ? a.w + " / " + a.h : "3 / 2";
    var total = concept.versions.reduce(function (n, v) { return n + v.files.length; }, 0);
    var meta = [concept.versions.length > 1 ? versionTitle(main, 2) : "", total > 1 ? total + " images" : ""].filter(Boolean).join(" · ");
    var code = concept.base.split("-")[0].toUpperCase();
    var html = '<article class="concept">' +
      '<button type="button" class="thumb" style="aspect-ratio:' + aspect + '" data-lightbox="concepts" data-path="' + esc(a.path) + '" aria-label="View ' + esc(concept.title) + ' fullscreen">' +
      imgHtml(a, [480, 640, 960, 1280], "(min-width: 1000px) 30vw, (min-width: 700px) 45vw, 92vw", concept.title) + "</button>" +
      '<div class="concept-footer"><span class="concept-code">' + esc(code) +
      (fresh ? '<span class="new">New</span>' : "") + "</span>" +
      '<h4 class="concept-title">' + esc(concept.title) + "</h4>" +
      (meta ? '<p class="concept-meta">' + esc(meta) + "</p>" : "") +
      noteButton({ key: "file/" + a.path, file: a.path, code: code, title: concept.title, detail: meta }) +
      "</div>";
    if (rest.length) {
      html += '<ul class="versions">' + rest.map(function (r) {
        return '<li class="' + (r.previous ? "previous" : "") + '"><button type="button" class="thumb" data-lightbox="concepts" data-path="' +
          esc(r.item.path) + '" aria-label="' + esc(concept.title + ", " + r.label) + '">' +
          imgHtml(r.item, [160, 320], "88px", "") + '</button><span class="versions-label">' + esc(r.label) + "</span>" +
          noteButton({ key: "file/" + r.item.path, file: r.item.path, code: code,
            title: concept.title + " · " + r.label }, "Note", "note-button--mini") + "</li>";
      }).join("") + "</ul>";
    }
    return element(html + "</article>");
  }

  // ------------------------------------------------------------------ experiments

  var experimentsLightboxList = [];

  function folderTitle(folder) {
    if (!folder) return "";
    var parts = folder.split("/");
    if (parts[0] === "frames" && parts[1]) return "Frames from " + parts.slice(1).join(" / ").replace(/_/g, " ");
    if (parts[0] === "frames") return "Loose frames";
    if (parts[0] === "sync") return "Lip sync";
    return folder.replace(/[_/]+/g, " ");
  }

  function paintExperiments() {
    var groups = data.experiments || [];
    $("info-experiments").textContent = data.counters.experiments ? data.counters.experiments + " files" : "";
    experimentsLightboxList = [];
    groups.forEach(function (g) {
      g.items.forEach(function (it) {
        if (it.type !== "image") return;
        var h = humanize(it.name);
        experimentsLightboxList.push({
          item: it, title: h.text, code: folderTitle(g.folder) || "Experiments",
          meta: [h.seed ? "seed " + h.seed : "", it.w ? it.w + " × " + it.h : "", megabytes(it.bytes), shortDate(it.mtime)].filter(Boolean).join(" · "),
        });
      });
    });
    var body = $("experiments-body");
    if (!groups.length) {
      body.innerHTML = '<p class="empty">No experiments yet.<small>The videos and images in shots/experiments/ will show up here.</small></p>';
      return;
    }
    if (body.querySelector(".empty")) body.innerHTML = "";
    reconcile(body, groups, function (g) { return "x-" + g.folder; },
      function (g) { return signature(g.items.map(function (i) { return [i.path, i.mtime, isNew(i.path)]; })); },
      buildExperimentGroup);
  }

  function buildExperimentGroup(g) {
    if (!g.folder) {
      return element('<div class="experiments-main">' + g.items.map(function (it) {
        var h = humanize(it.name);
        var meta = [h.seed ? "seed " + h.seed : "", it.duration ? secondsText(it.duration) : "", it.w ? it.w + " × " + it.h : "", shortDate(it.mtime)].filter(Boolean).join(" · ");
        var media = it.type === "video"
          ? videoHtml(it, [480, 640, 960], "(min-width: 1000px) 30vw, 92vw", h.text)
          : '<button type="button" class="thumb" style="aspect-ratio:' + (it.w ? it.w + "/" + it.h : "16/9") + '" data-lightbox="experiments" data-path="' + esc(it.path) + '" aria-label="View ' + esc(h.text) + '">' +
            imgHtml(it, [480, 640, 960, 1280], "(min-width: 1000px) 30vw, 92vw", h.text) + "</button>";
        return '<figure class="experiment" style="margin:0">' + media + '<figcaption class="experiment-footer"><span class="experiment-title">' + esc(h.text) +
          "</span>" + newBadge(it.path) + '<span class="experiment-meta">' + esc(meta) + "</span>" + fileNoteButton(it, "Experiments", h.text, meta) + "</figcaption></figure>";
      }).join("") + "</div>");
    }
    var wide = g.items.length <= 4;
    return element('<div class="sheet"><h3 class="sheet-title">' + esc(folderTitle(g.folder)) + "<small>" + g.items.length +
      (g.items.length === 1 ? " image" : " images") + " · " + esc(shortDate(g.mtime)) + "</small>" +
      (g.items.some(function (i) { return isNew(i.path); }) ? '<span class="new">New</span>' : "") +
      '</h3><div class="sheet-grid' + (wide ? " sheet-grid--wide" : "") + '">' + g.items.map(function (it) {
        var note = fileNoteButton(it, folderTitle(g.folder), humanize(it.name).text, it.name, "note-button--mini");
        if (it.type === "video") return '<div class="cell">' + videoHtml(it, [320, 480], "46vw", it.name) + note + "</div>";
        return '<div class="cell"><button type="button" class="thumb" style="aspect-ratio:' + (it.w ? it.w + "/" + it.h : "16/9") + '" data-lightbox="experiments" data-path="' +
          esc(it.path) + '" aria-label="View ' + esc(it.name) + '">' + imgHtml(it, wide ? [480, 640, 960] : [320, 480], wide ? "(min-width: 1000px) 30vw, 92vw" : "(min-width: 1000px) 12vw, 46vw", it.name) + "</button>" + note + "</div>";
      }).join("") + "</div></div>");
  }

  // ------------------------------------------------------------------ storyboard

  function statusIcon(status) {
    var stroke = 'fill="none" stroke="currentColor" stroke-width="1.4"';
    var shapes = {
      no_frame: '<rect x="1.5" y="1.5" width="10" height="10" ' + stroke + ' stroke-dasharray="2 2"/>',
      frame_candidate: '<circle cx="6.5" cy="6.5" r="5" ' + stroke + "/>",
      frame_chosen: '<circle cx="6.5" cy="6.5" r="5.2" fill="currentColor"/>',
      clip_candidate: '<path d="M2.5 1.5v10l9-5z" ' + stroke + "/>",
      clip_chosen: '<path d="M2.5 1.5v10l9-5z" fill="#c8a25a"/>',
    };
    return '<svg viewBox="0 0 13 13" aria-hidden="true">' + (shapes[status] || shapes.no_frame) + "</svg>";
  }

  function shotSection(p) {
    var sections = song().sections;
    var byId = sections.filter(function (s) { return s.id === p.section || s.name === p.section; })[0];
    if (byId) return byId;
    var t = Number(p.start) || 0;
    var found = sections[0];
    sections.forEach(function (s) { if (s.start <= t + 0.01) found = s; });
    return found;
  }

  function shotVerses(p) {
    var start = Number(p.start) || 0, end = Number(p.end) || start;
    return song().verses.filter(function (v) { return v.end > start + 0.05 && v.start < end - 0.05; });
  }

  function paintStoryboard() {
    var list = shots();
    var c = data.counters;
    var body = $("storyboard-body");
    if (!list.length) {
      $("info-storyboard").textContent = "";
      body.innerHTML = '<p class="empty">The storyboard will come once the concepts are approved.<small>Every shot will show up here with its timecode, the line that plays, its key frame and, later, its clip.</small></p>';
      return;
    }
    $("info-storyboard").textContent = c.with_frame + " of " + c.shots + " shots with a frame · " + c.with_clip + " with a clip";
    if (body.querySelector(".empty")) body.innerHTML = "";
    var bySection = [];
    list.forEach(function (p) {
      var s = shotSection(p);
      var last = bySection[bySection.length - 1];
      if (!last || last.section !== s) bySection.push({ section: s, shots: [p] });
      else last.shots.push(p);
    });
    reconcile(body, bySection, function (g) { return "s-" + g.section.id + "-" + g.shots[0].id; },
      function (g) { return signature([g.section.name, g.shots.length]); },
      function (g) {
        return element('<div class="sb-section"><div class="sb-section-head"><h3>' + esc(g.section.name) + '</h3><span class="tc">' +
          tc(g.section.start) + " – " + tc(g.section.end) + '</span><span class="tc sb-count"></span></div><div class="sb-shots"></div></div>');
      });
    bySection.forEach(function (g) {
      var el = body.querySelector('[data-key="s-' + g.section.id + "-" + g.shots[0].id + '"]');
      el.querySelector(".sb-count").textContent = g.shots.length + (g.shots.length === 1 ? " shot" : " shots");
      reconcile(el.querySelector(".sb-shots"), g.shots, function (p) { return "sh-" + p.id; },
        function (p) {
          return signature([p, isNew((shotMedia(p) || { item: { path: "" } }).item.path)]);
        }, buildShot);
    });
    if (shotIndex >= 0 && list[shotIndex]) {
      var row = document.getElementById("shot-" + list[shotIndex].id);
      if (row) row.classList.add("active");
    }
  }

  function shotContext(p, file, about) {
    var start = Number(p.start) || 0, end = Number(p.end) || start;
    return { key: "shot/" + p.id, file: file || null, code: "Shot " + p.id, title: p.title || p.id,
      detail: tc(start) + " – " + tc(end) + " · " + secondsText(end - start), about: about || "" };
  }

  function buildShot(p) {
    var media = shotMedia(p);
    var start = Number(p.start) || 0, end = Number(p.end) || start;
    var verses = p.lyrics ? [{ text: p.lyrics, who: (shotVerses(p)[0] || {}).who || "unsure" }] : shotVerses(p);
    var image;
    if (media) {
      image = '<button type="button" class="thumb" data-lightbox="storyboard" data-path="' + esc(media.poster.path) + '" aria-label="View the frame of shot ' + esc(p.id) + '">' +
        imgHtml(media.poster, [480, 640, 960], "(min-width: 760px) 40vw, 92vw", p.title || p.id, ' style="aspect-ratio:16/9"') + "</button>";
    } else {
      image = '<div class="slate"><p class="slate-production">' + esc(p.id) + '</p><dl class="slate-data"><div><dt>Timecode</dt><dd class="tc">' +
        tc(start) + "</dd></div><div><dt>Duration</dt><dd class=\"tc\">" + secondsText(end - start) + "</dd></div></dl></div>";
    }
    var shotData = [["Camera", p.camera], ["Place", p.place], ["Characters", (p.characters || []).join(", ")], ["Type", p.type]]
      .filter(function (d) { return d[1]; });
    var candidates = [];
    (p.frames || []).forEach(function (f) { candidates.push({ item: f, type: "image", label: "Seed " + f.seed }); });
    if (p.chosen_frame) candidates.unshift({ item: p.chosen_frame, type: "image", label: "Chosen frame", chosen: true });
    (p.clips || []).forEach(function (f) { candidates.push({ item: f, type: "video", label: "Clip, seed " + f.seed }); });
    if (p.chosen_clip) candidates.unshift({ item: p.chosen_clip, type: "video", label: "Chosen clip", chosen: true });
    var fresh = candidates.some(function (c) { return isNew(c.item.path); });

    var html = '<article class="shot" id="shot-' + esc(p.id) + '"><div class="shot-image">' + image + "</div><div>" +
      '<p class="shot-tc"><span class="shot-id">' + esc(p.id) + '</span><span class="tc">' + tc(start) + " – " + tc(end) +
      '</span><span class="tc duration">' + secondsText(end - start) + "</span>" + (fresh ? '<span class="new">New</span>' : "") + "</p>" +
      '<h4 class="shot-title">' + esc(p.title || "Untitled") + "</h4>" +
      '<p class="status status--' + esc(p.status) + '">' + statusIcon(p.status) + esc(SHOT_STATUSES[p.status] || p.status) + "</p>" +
      (p.description ? '<p class="shot-desc">' + esc(p.description) + "</p>" : "") +
      (shotData.length ? '<dl class="shot-data">' + shotData.map(function (d) { return "<dt>" + d[0] + "</dt><dd>" + esc(d[1]) + "</dd>"; }).join("") + "</dl>" : "") +
      verses.map(function (v) {
        return '<blockquote class="shot-verse who-' + esc(v.who) + '">“' + esc(v.text) + '”<span class="who who-' + esc(v.who) + '">' +
          esc(WHO_NAMES[v.who] || "") + "</span></blockquote>";
      }).join("");
    if (candidates.length) {
      html += '<ul class="candidates">' + candidates.map(function (c) {
        var body = c.type === "video"
          ? videoHtml(c.item, [160, 320], "132px", c.label, true)
          : '<button type="button" class="thumb" data-lightbox="storyboard" data-path="' + esc(c.item.path) + '" aria-label="' + esc(c.label) + '">' +
            imgHtml(c.item, [160, 320], "132px", "") + "</button>";
        return '<li class="' + (c.chosen ? "chosen" : "") + '">' + body + '<span class="candidates-label">' + esc(c.label) + "</span>" +
          noteButton(shotContext(p, c.item.path, c.label), "Note", "note-button--mini", true) + "</li>";
      }).join("") + "</ul>";
    }
    html += '<p class="shot-actions"><button type="button" class="text-button" data-listen="' + start + '">' +
      '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 1v10l9-5z"/></svg>Listen to this shot</button>' +
      noteButton(shotContext(p), "Shot notes") + "</p></div></article>";
    return element(html);
  }

  function storyboardLightboxList() {
    var list = [];
    shots().forEach(function (p) {
      var images = [];
      if (p.chosen_frame) images.push([p.chosen_frame, "Chosen frame"]);
      (p.frames || []).forEach(function (f) { images.push([f, "Seed " + f.seed]); });
      images.forEach(function (pair) {
        list.push({
          shot: p, about: pair[1], item: pair[0], title: p.title || p.id, code: "Shot " + p.id + " · " + tc(Number(p.start)),
          meta: [pair[1], pair[0].w ? pair[0].w + " × " + pair[0].h : "", megabytes(pair[0].bytes)].filter(Boolean).join(" · "),
          prompt: p.description || "",
        });
      });
    });
    return list;
  }

  // ------------------------------------------------------------------ edit and log

  function basicMarkdown(text) {
    var lines = text.split(/\r?\n/), html = [], inList = false;
    function closeList() { if (inList) { html.push("</ul>"); inList = false; } }
    lines.forEach(function (l) {
      var m;
      if ((m = /^(#{1,4})\s+(.*)/.exec(l))) { closeList(); html.push("<h4>" + esc(m[2]) + "</h4>"); }
      else if ((m = /^\s*[-*]\s+(.*)/.exec(l))) { if (!inList) { html.push("<ul>"); inList = true; } html.push("<li>" + esc(m[1]) + "</li>"); }
      else if (l.trim()) { closeList(); html.push("<p>" + esc(l) + "</p>"); }
      else closeList();
    });
    closeList();
    return html.join("");
  }

  function downloadHtml(m, cls) {
    var size = m.bytes ? " · " + Math.round(m.bytes / 1e6) + " MB" : "";
    return '<a class="note-button download-button' + (cls ? " " + cls : "") + '" href="' + esc(original(m)) +
      '?download=1" download="' + esc(m.name) + '">Download' + size + "</a>";
  }

  function paintEdit() {
    var edits = data.edits || [];
    var covers = data.covers || [];
    var sig = signature([edits.map(function (m) { return [m.path, m.mtime]; }), data.edit_notes,
      covers.map(function (p) { return [p.path, p.mtime, p.title]; })]);
    $("info-edit").textContent = edits.length ? edits.length + (edits.length === 1 ? " cut" : " cuts") : "";
    if (sigs.edit === sig) return;
    var body = $("edit-body");
    if (body.querySelector("video")) return; // a cut is open: we do not interrupt it; it updates on reload
    sigs.edit = sig;
    if (!edits.length) {
      body.innerHTML = '<p class="empty">No cut yet.<small>The edit starts once the shots have chosen clips.</small></p>';
      return;
    }
    var latest = edits[0];
    var html = '<figure class="edit-featured" style="margin:0"><div class="edit-video">' +
      videoHtml(latest, [640, 960, 1280], "(min-width: 1000px) 70vw, 92vw", humanize(latest.name).text) +
      '</div><figcaption class="edit-footer"><span class="edit-title">' + esc(humanize(latest.name).text) + "</span>" +
      newBadge(latest.path) + '<span class="edit-meta">Latest cut · ' + esc(shortDate(latest.mtime)) +
      (latest.duration ? " · " + tc(latest.duration) : "") + "</span>" + downloadHtml(latest) + fileNoteButton(latest, "Edit", humanize(latest.name).text, "") + "</figcaption></figure>";
    // The covers go right below the latest cut, before the older cuts, so there is no need to scroll the whole list.
    if (covers.length) {
      html += '<h3 class="edit-subtitle">Covers</h3><ul class="edit-list edit-covers">' + covers.map(function (p) {
        var size = !p.bytes ? "" : " · " + (p.bytes >= 1e6 ? (p.bytes / 1e6).toFixed(1) + " MB" : Math.round(p.bytes / 1e3) + " KB");
        return '<li><div class="edit-video">' + imgHtml(p, [480, 640], "(min-width: 1000px) 30vw, 92vw", p.title) +
          '</div><p class="edit-footer"><span class="experiment-title">' + esc(p.title) + '</span><span class="edit-meta">' +
          (p.w && p.h ? p.w + " × " + p.h : "") + '</span><a class="note-button download-button note-button--mini" href="' + esc(original(p)) +
          '?download=1" download="' + esc(p.name) + '">Download' + size + "</a></p></li>";
      }).join("") + "</ul>";
    }
    if (edits.length > 1) {
      html += '<ul class="edit-list">' + edits.slice(1).map(function (m) {
        return '<li><div class="edit-video">' + videoHtml(m, [480, 640], "(min-width: 1000px) 30vw, 92vw", humanize(m.name).text) +
          '</div><p class="edit-footer"><span class="experiment-title">' + esc(humanize(m.name).text) + '</span><span class="edit-meta">' +
          esc(shortDate(m.mtime)) + (m.duration ? " · " + tc(m.duration) : "") + "</span>" + downloadHtml(m, "note-button--mini") +
          fileNoteButton(m, "Edit", humanize(m.name).text, "", "note-button--mini") + "</p></li>";
      }).join("") + "</ul>";
    }
    if (data.edit_notes) html += '<div class="notes">' + basicMarkdown(data.edit_notes) + "</div>";
    body.innerHTML = html;
  }

  function paintLog() {
    var log = ((data.status || {}).log || []).slice().reverse();
    $("info-log").textContent = log.length ? log.length + (log.length === 1 ? " entry" : " entries, newest first") : "";
    var body = $("log-body");
    if (!log.length) { body.innerHTML = '<li><span></span><span class="log-text dim">No entries yet.</span></li>'; return; }
    reconcile(body, log, function (r) { return "r-" + r.time + "-" + r.text.slice(0, 40); }, function (r) { return signature(r); },
      function (r) {
        return element('<li><span class="log-time tc">' + esc(r.time) + '</span><span class="log-text">' + esc(r.text) + "</span></li>");
      });
  }

  // ------------------------------------------------------------------ fullscreen lightbox

  var lightbox = {
    el: $("lightbox"), img: $("lightbox-img"), stage: $("lightbox-stage"),
    list: [], index: 0, origin: "", scale: 1, x: 0, y: 0, pushed: false, focus: null,
  };

  function listForLightbox(origin) {
    if (origin === "experiments") return experimentsLightboxList;
    if (origin === "storyboard") return storyboardLightboxList();
    return conceptsLightboxList;
  }

  function lightboxContext(entry) {
    var it = entry.item;
    if (entry.shot) {
      var ctx = shotContext(entry.shot, it.path, entry.about);
      return ctx;
    }
    return { key: "file/" + it.path, file: it.path, code: entry.code || "", title: entry.title, detail: entry.meta || "" };
  }

  function openLightbox(origin, path, noHistory) {
    var list = listForLightbox(origin);
    var i = list.findIndex(function (x) { return x.item.path === path; });
    if (i < 0) return false;
    if (lightbox.el.hidden) lightbox.focus = document.activeElement;
    lightbox.list = list; lightbox.origin = origin; lightbox.index = i;
    lightbox.el.hidden = false;
    document.documentElement.style.overflow = "hidden";
    showInLightbox();
    if (!noHistory) {
      history.pushState({ lightbox: true }, "", "#view=" + origin + ":" + encodeURIComponent(path));
      lightbox.pushed = true;
    }
    var openNotesNow = panel.lightboxPref === null ? (NOTES_OPEN || window.innerWidth >= SIDE_PANEL_WIDTH) : panel.lightboxPref;
    if (openNotesNow) openNotes(lightboxContext(lightbox.list[lightbox.index]), true);
    $("lightbox-close").focus();
    updateMini();
    return true;
  }

  function closeLightbox(fromHistory) {
    if (lightbox.el.hidden) return;
    releasePanelFromLightbox();
    lightbox.el.hidden = true;
    document.documentElement.style.overflow = "";
    lightbox.img.removeAttribute("src");
    if (!fromHistory) {
      if (lightbox.pushed) history.back();
      else history.replaceState(null, "", location.pathname + location.search);
    }
    lightbox.pushed = false;
    if (lightbox.focus && lightbox.focus.isConnected) lightbox.focus.focus({ preventScroll: true });
    updateMini();
  }

  function showInLightbox() {
    var entry = lightbox.list[lightbox.index];
    if (!entry) return;
    var it = entry.item;
    resetZoom();
    $("lightbox-loading").hidden = false;
    lightbox.img.onload = function () { $("lightbox-loading").hidden = true; };
    lightbox.img.removeAttribute("srcset");
    lightbox.img.src = thumb(it, 1280);
    lightbox.img.srcset = srcset(it, [960, 1280, 1920]);
    lightbox.img.sizes = "100vw";
    lightbox.img.alt = entry.title;
    $("lightbox-counter").textContent = (lightbox.index + 1) + " / " + lightbox.list.length;
    $("lightbox-code").textContent = entry.code || "";
    $("lightbox-title").textContent = entry.title;
    $("lightbox-meta").textContent = entry.meta || "";
    var link = $("lightbox-original");
    link.href = original(it);
    link.textContent = "View original";
    if (it.bytes) {
      var size = document.createElement("span");
      size.className = "lightbox-original-size";
      size.textContent = " (" + megabytes(it.bytes) + ")";
      link.appendChild(size);
    }
    $("lightbox-prompt").hidden = !entry.prompt;
    $("lightbox-prompt-text").textContent = entry.prompt || "";
    $("lightbox-prev").disabled = lightbox.index === 0;
    $("lightbox-next").disabled = lightbox.index === lightbox.list.length - 1;
    $("lightbox-prev").style.visibility = lightbox.index === 0 ? "hidden" : "";
    $("lightbox-next").style.visibility = lightbox.index === lightbox.list.length - 1 ? "hidden" : "";
    var next = lightbox.list[lightbox.index + 1];
    if (next) { var pre = new Image(); pre.src = thumb(next.item, 1280); }
    if (lightbox.pushed) history.replaceState({ lightbox: true }, "", "#view=" + lightbox.origin + ":" + encodeURIComponent(it.path));
    syncLightboxNotes();
  }

  function moveLightbox(step) {
    var index = lightbox.index + step;
    if (index < 0 || index >= lightbox.list.length) return;
    lightbox.index = index;
    showInLightbox();
  }

  function applyZoom() {
    lightbox.img.style.transform = lightbox.scale === 1 ? "" :
      "translate(" + lightbox.x.toFixed(1) + "px," + lightbox.y.toFixed(1) + "px) scale(" + lightbox.scale.toFixed(3) + ")";
    lightbox.el.classList.toggle("zoomed", lightbox.scale > 1);
    $("lightbox-zoom").setAttribute("aria-pressed", lightbox.scale > 1 ? "true" : "false");
    $("lightbox-zoom").setAttribute("aria-label", lightbox.scale > 1 ? "Zoom out" : "Zoom in");
    if (lightbox.scale > 1.3 && !lightbox.img.dataset.large) {
      lightbox.img.dataset.large = "1";
      lightbox.img.removeAttribute("srcset");
      lightbox.img.src = thumb(lightbox.list[lightbox.index].item, 1920);
    }
  }

  function resetZoom() {
    lightbox.scale = 1; lightbox.x = 0; lightbox.y = 0;
    delete lightbox.img.dataset.large;
    applyZoom();
  }

  /* Scales around a point of the screen (cx, cy), with the transform origin at 0 0. */
  function zoomAt(newScale, cx, cy) {
    var box = lightbox.img.getBoundingClientRect();
    var baseX = box.left - lightbox.x, baseY = box.top - lightbox.y;
    var scale = Math.max(1, Math.min(6, newScale));
    var px = (cx - baseX - lightbox.x) / lightbox.scale;
    var py = (cy - baseY - lightbox.y) / lightbox.scale;
    lightbox.x = cx - baseX - px * scale;
    lightbox.y = cy - baseY - py * scale;
    lightbox.scale = scale;
    if (scale === 1) { lightbox.x = 0; lightbox.y = 0; }
    applyZoom();
  }

  function toggleZoom(cx, cy) {
    if (lightbox.scale > 1) resetZoom();
    else {
      var box = lightbox.img.getBoundingClientRect();
      zoomAt(2.5, cx == null ? box.left + box.width / 2 : cx, cy == null ? box.top + box.height / 2 : cy);
    }
  }

  (function lightboxGestures() {
    var pointers = {};
    var start = null;
    var lastTap = 0;
    function list() { return Object.keys(pointers).map(function (k) { return pointers[k]; }); }
    function distance(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }

    lightbox.stage.addEventListener("pointerdown", function (ev) {
      lightbox.stage.setPointerCapture(ev.pointerId);
      pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      var ps = list();
      if (ps.length === 1) {
        start = { x: ev.clientX, y: ev.clientY, ox: lightbox.x, oy: lightbox.y, t: Date.now() };
      } else if (ps.length === 2) {
        start = { pinch: distance(ps[0], ps[1]), scale: lightbox.scale };
      }
    });
    lightbox.stage.addEventListener("pointermove", function (ev) {
      if (!pointers[ev.pointerId] || !start) return;
      pointers[ev.pointerId] = { x: ev.clientX, y: ev.clientY };
      var ps = list();
      if (ps.length === 2 && start.pinch) {
        var cx = (ps[0].x + ps[1].x) / 2, cy = (ps[0].y + ps[1].y) / 2;
        zoomAt(start.scale * distance(ps[0], ps[1]) / start.pinch, cx, cy);
      } else if (ps.length === 1 && lightbox.scale > 1 && start.ox != null) {
        lightbox.x = start.ox + ev.clientX - start.x;
        lightbox.y = start.oy + ev.clientY - start.y;
        applyZoom();
      }
    });
    function release(ev) {
      var p = pointers[ev.pointerId];
      delete pointers[ev.pointerId];
      if (!p || !start) return;
      if (start.pinch) { start = null; return; }
      var dx = ev.clientX - start.x, dy = ev.clientY - start.y;
      var quick = Date.now() - start.t < 600;
      if (lightbox.scale === 1 && quick && Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.4) {
        moveLightbox(dx < 0 ? 1 : -1);
      } else if (lightbox.scale === 1 && quick && dy > 90 && Math.abs(dy) > Math.abs(dx) * 1.4) {
        closeLightbox();
      } else if (Math.abs(dx) < 8 && Math.abs(dy) < 8) {
        var now = Date.now();
        if (now - lastTap < 320) { toggleZoom(ev.clientX, ev.clientY); lastTap = 0; }
        else lastTap = now;
      }
      start = null;
    }
    lightbox.stage.addEventListener("pointerup", release);
    lightbox.stage.addEventListener("pointercancel", release);
    lightbox.stage.addEventListener("wheel", function (ev) {
      ev.preventDefault();
      var factor = Math.exp(-ev.deltaY * (ev.ctrlKey ? 0.01 : 0.002));
      zoomAt(lightbox.scale * factor, ev.clientX, ev.clientY);
    }, { passive: false });
  })();

  $("lightbox-close").addEventListener("click", function () { closeLightbox(); });
  $("lightbox-prev").addEventListener("click", function () { moveLightbox(-1); });
  $("lightbox-next").addEventListener("click", function () { moveLightbox(1); });
  $("lightbox-zoom").addEventListener("click", function () { toggleZoom(); });
  document.addEventListener("keydown", function (ev) {
    if (lightbox.el.hidden) return;
    // While writing a note, no lightbox shortcut (arrows, +, -, 0, space...) may fire.
    if (ev.target.closest && ev.target.closest("textarea, input") && ev.key !== "Tab") {
      if (ev.key === "Escape") ev.target.blur();
      return;
    }
    if (ev.key === "Escape") { ev.preventDefault(); closeLightbox(); }
    else if (ev.key === "ArrowRight") { ev.preventDefault(); moveLightbox(1); }
    else if (ev.key === "ArrowLeft") { ev.preventDefault(); moveLightbox(-1); }
    else if (ev.key === "+" || ev.key === "=") zoomAt(lightbox.scale * 1.5, innerWidth / 2, innerHeight / 2);
    else if (ev.key === "-") zoomAt(lightbox.scale / 1.5, innerWidth / 2, innerHeight / 2);
    else if (ev.key === "0") resetZoom();
    else if (ev.key === "Tab") { // focus trapped inside the dialog
      var focusable = lightbox.el.querySelectorAll("a[href], button:not([disabled]), summary, textarea");
      focusable = Array.prototype.filter.call(focusable, function (f) { return f.offsetParent !== null && f.style.visibility !== "hidden"; });
      if (!focusable.length) return;
      var first = focusable[0], last = focusable[focusable.length - 1];
      if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
      else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
    }
  });
  /* The lightbox follows the URL (#view=<origin>:<path>): back closes it, a link opens it. */
  function openFromHash() {
    var m = /^#view=([a-z]+):(.+)$/.exec(location.hash);
    if (!m) { if (!lightbox.el.hidden) closeLightbox(true); return; }
    var path = decodeURIComponent(m[2]);
    var current = lightbox.list[lightbox.index];
    if (data && (lightbox.el.hidden || !current || current.item.path !== path)) openLightbox(m[1], path, true);
  }
  window.addEventListener("popstate", openFromHash);
  window.addEventListener("hashchange", openFromHash);

  document.addEventListener("click", function (ev) {
    var open = ev.target.closest("[data-lightbox]");
    if (open) { ev.preventDefault(); openLightbox(open.dataset.lightbox, open.dataset.path); return; }
    var facade = ev.target.closest(".video-facade");
    if (facade) { activateVideo(facade); return; }
    var note = ev.target.closest("[data-note-key]");
    if (note) { openNotesFromButton(note); return; }
    var listen = ev.target.closest("[data-listen]");
    if (listen) { seek(parseFloat(listen.dataset.listen), true); centerTrack(); }
  });

  // ------------------------------------------------------------------ active navigation

  if ("IntersectionObserver" in window) {
    var links = document.querySelectorAll("[data-nav]");
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        links.forEach(function (a) {
          var active = a.dataset.nav === e.target.id;
          a.setAttribute("aria-current", active ? "true" : "false");
          if (active && window.innerWidth < 900) a.closest(".nav-list").scrollLeft = a.offsetLeft - 60;
        });
      });
    }, { rootMargin: "-45% 0px -50% 0px" });
    document.querySelectorAll("main > section").forEach(function (s) { observer.observe(s); });
  }

  // ------------------------------------------------------------------ demo mode

  /* A sample storyboard in memory, with concept images and experiment clips that already exist.
     It does not create any file in the project. */
  function demoStoryboard(d) {
    var images = [];
    categoryOrder().forEach(function (cat) {
      (d.concepts[cat] || []).forEach(function (c) { images.push({ title: c.title, item: c.versions[0].files[0] }); });
    });
    var clips = [];
    (d.experiments || []).forEach(function (g) { g.items.forEach(function (it) { if (it.type === "video") clips.push(it); }); });
    var c = d.song;
    var cuts = [0];
    c.sections.forEach(function (s) {
      cuts.push(s.start);
      var length = s.end - s.start;
      if (length > 6 && c.bar && c.bar.duration > 0) {
        var step = c.bar.duration * 2;
        var t = c.bar.start + Math.ceil((s.start - c.bar.start) / step + 0.01) * step;
        for (; t < s.end - 1.5; t += step) cuts.push(t);
      }
    });
    cuts.push(c.duration);
    cuts = cuts.map(function (t) { return Math.round(t * 100) / 100; })
      .sort(function (a, b) { return a - b; })
      .filter(function (t, i, l) { return i === 0 || t - l[i - 1] > 0.9; });
    var cameras = ["Wide shot, drone in a slow orbit", "Close-up, 85 mm, static camera", "Lateral tracking shot at ground level",
      "Low angle, wide lens", "Medium shot, steadicam moving in", "Detail shot, macro"];
    var actions = ["looks at the camera and sings", "walks towards the horizon", "slowly turns towards the light",
      "looks up, surprised"];
    var list = [];
    for (var i = 0; i < cuts.length - 1; i++) {
      var base = images[i % Math.max(1, images.length)] || { title: "Shot" };
      var id = "P" + (i + 1 < 10 ? "0" : "") + (i + 1);
      var shot = {
        id: id, start: cuts[i], end: cuts[i + 1], title: base.title,
        description: base.title + " " + actions[i % actions.length] + ".", camera: cameras[i % cameras.length],
        characters: [], place: "", type: "", frames: [], chosen_frame: null, clips: [], chosen_clip: null,
      };
      var kind = i % 7 === 3 ? "none" : i % 5 === 1 ? "clip" : i % 3 === 0 ? "candidates" : "chosen";
      if (kind === "candidates" && base.item) {
        shot.frames = [base.item, (images[(i + 5) % images.length] || base).item];
      } else if (kind === "chosen" && base.item) {
        shot.chosen_frame = base.item;
      } else if (kind === "clip" && clips.length) {
        shot.chosen_frame = base.item;
        shot.chosen_clip = clips[i % clips.length];
      }
      shot.status = shot.chosen_clip ? "clip_chosen" : shot.chosen_frame ? "frame_chosen" :
        shot.frames.length ? "frame_candidate" : "no_frame";
      list.push(shot);
    }
    d.storyboard = { exists: true, shots: list };
    d.counters.shots = list.length;
    d.counters.with_frame = list.filter(function (p) { return p.frames.length || p.chosen_frame; }).length;
    d.counters.with_clip = list.filter(function (p) { return p.chosen_clip; }).length;
  }

  // ------------------------------------------------------------------ notes

  /* A single notes card for the whole page: a side panel on wide screens, a bottom sheet on the phone.
     It opens from any .note-button (cards, sections, phases, shot) and from the lightbox, where the
     same element moves inside the dialog. All note text goes in through textContent. */

  var notes = [];
  var notesByKey = {};
  var notesEtag = null;
  var notesVersion = 0;       // goes up with every local change: an answer to an older poll is discarded
  var fetchingNotes = false;
  var drafts = {};            // key -> { text, verdict }
  var panel = { el: $("notes-panel"), ctx: null, open: false, inLightbox: false, sending: false, lightboxPref: null, listSig: "" };

  function slug(text) { return String(text).toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "") || "x"; }

  function make(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  /* ctx: { key, file, code, title, detail, about }. `only`: the mark counts only the notes on that file. */
  function noteButton(ctx, label, cls, only) {
    return '<button type="button" class="note-button ' + (cls || "") + '" data-note-key="' + esc(ctx.key) + '"' +
      (ctx.file ? ' data-note-file="' + esc(ctx.file) + '"' : "") + (only ? ' data-note-only="1"' : "") +
      ' data-note-code="' + esc(ctx.code || "") + '" data-note-title="' + esc(ctx.title || "") +
      '" data-note-detail="' + esc(ctx.detail || "") + '" data-note-about="' + esc(ctx.about || "") +
      '" aria-label="' + esc("Note about " + (ctx.title || ctx.code || "this")) + '">' +
      '<span class="note-label">' + esc(label || "Note") + '</span><span class="note-mark"></span></button>';
  }

  function fileNoteButton(item, code, title, detail, cls) {
    return noteButton({ key: "file/" + item.path, file: item.path, code: code, title: title, detail: detail }, "Note", cls);
  }

  function indexNotes() {
    notesByKey = {};
    notes.forEach(function (n) { (notesByKey[n.key] = notesByKey[n.key] || []).push(n); });
  }

  function notesFor(key, file) {
    var list = notesByKey[key] || [];
    return file ? list.filter(function (n) { return n.file === file; }) : list;
  }

  function notesSummary(list) {
    if (!list.length) return null;
    var last = null;
    list.forEach(function (n) { if (n.verdict) last = n.verdict; });
    var waiting = list.some(function (n) { return !n.handled; });
    var answered = list.some(function (n) { return n.answer; });
    return { n: list.length, verdict: last, state: waiting ? "waiting" : answered ? "answered" : "handled" };
  }

  /* The mark of every button: how many notes, the last verdict and whether an answer is missing. Touches the DOM only on change. */
  function updateMarks() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-note-key]"), function (b) {
      var r = notesSummary(notesFor(b.dataset.noteKey, b.dataset.noteOnly ? b.dataset.noteFile : null));
      var sig = r ? r.n + "|" + r.verdict + "|" + r.state : "";
      if (b.dataset.noteSig === sig) return;
      b.dataset.noteSig = sig;
      var mark = b.querySelector(".note-mark");
      mark.textContent = "";
      b.classList.toggle("with-notes", !!r);
      if (!r) { delete b.dataset.status; b.removeAttribute("title"); return; }
      b.dataset.status = r.state;
      mark.appendChild(make("span", "note-n", r.n));
      if (r.verdict) mark.appendChild(make("span", "note-v note-v--" + r.verdict, VERDICT_NAMES[r.verdict]));
      mark.appendChild(make("span", "note-e", NOTE_STATE_NAMES[r.state]));
      b.title = r.n + (r.n === 1 ? " note" : " notes") + " · " + NOTE_STATE_NAMES[r.state];
    });
  }

  function updateNotesCounter() {
    var pending = notes.filter(function (n) { return !n.handled; }).length;
    $("notes-pending").textContent = pending
      ? pending + (pending === 1 ? " note waiting" : " notes waiting")
      : (notes.length ? "All notes handled" : "");
  }

  function updateNotesOnPage() {
    updateMarks();
    updateNotesCounter();
    updateLightboxNotesButton();
    if (panel.open) paintNotesList(false);
  }

  function updateLightboxNotesButton() {
    var entry = lightbox.list[lightbox.index];
    var n = entry && !lightbox.el.hidden ? notesFor(lightboxContext(entry).key).length : 0;
    $("lightbox-notes-n").textContent = n ? "(" + n + ")" : "";
    $("lightbox-notes").setAttribute("aria-pressed", panel.open && panel.inLightbox ? "true" : "false");
  }

  // -- panel

  function currentVerdict() {
    var pressed = panel.el.querySelector(".notes-vote[aria-pressed=true]");
    return pressed ? pressed.dataset.verdict : null;
  }

  function setVerdict(value) {
    Array.prototype.forEach.call(panel.el.querySelectorAll(".notes-vote"), function (b) {
      b.setAttribute("aria-pressed", b.dataset.verdict === value ? "true" : "false");
    });
  }

  function saveDraft() {
    if (!panel.ctx) return;
    var text = $("notes-text").value, v = currentVerdict();
    if (text || v) drafts[panel.ctx.key] = { text: text, verdict: v };
    else delete drafts[panel.ctx.key];
  }

  function loadDraft() {
    var d = drafts[panel.ctx.key] || { text: "", verdict: null };
    $("notes-text").value = d.text;
    setVerdict(d.verdict);
  }

  function showNoteError(message) {
    $("notes-error").textContent = message || "";
    $("notes-error").hidden = !message;
  }

  function fileName(path) { return path.split("/").pop(); }

  function paintNotesContext() {
    var ctx = panel.ctx;
    $("notes-code").textContent = ctx.code || "";
    $("notes-title").textContent = ctx.title || "";
    $("notes-detail").textContent = ctx.detail || "";
    $("notes-detail").hidden = !ctx.detail;
    var about = $("notes-about");
    about.hidden = !ctx.file || /^file\//.test(ctx.key);
    if (!about.hidden) {
      var img = $("notes-about-img");
      img.hidden = false;
      img.onerror = function () { img.hidden = true; };
      img.src = thumb({ path: ctx.file, mtime: 0 }, 160);
      $("notes-about-name").textContent = (ctx.about ? ctx.about + " · " : "") + fileName(ctx.file);
    }
    $("notes-text").placeholder = /^(general|section)\//.test(ctx.key + "/") ? "Write your note…" : "What would you change…";
    $("notes-send").disabled = DEMO_MODE;
    $("notes-help").textContent = DEMO_MODE ? "Demo: notes are not sent." : "Cmd or Ctrl + Enter to send";
    showNoteError("");
  }

  function noteElement(n) {
    var art = make("article", "note note--" + (n.handled ? "handled" : "waiting"));
    art.dataset.id = n.id;
    var head = make("p", "note-head");
    var ms = Date.parse(n.date);
    head.appendChild(make("span", "note-date tc", isNaN(ms) ? "" : shortDate(ms / 1000)));
    if (n.verdict) head.appendChild(make("span", "note-chip note-chip--" + n.verdict, VERDICT_NAMES[n.verdict] || ""));
    if (!n.handled) head.appendChild(make("span", "note-status", "waiting"));
    if (!n.handled && !DEMO_MODE) {
      var del = make("button", "note-delete", "delete");
      del.type = "button";
      del.dataset.delete = n.id;
      head.appendChild(del);
    }
    art.appendChild(head);
    if (n.file && !/^file\//.test(n.key)) {
      var f = make("p", "note-file");
      var img = document.createElement("img");
      img.alt = ""; img.width = 48; img.height = 27; img.loading = "lazy";
      img.onerror = function () { img.hidden = true; };
      img.src = thumb({ path: n.file, mtime: 0 }, 160);
      f.appendChild(img);
      f.appendChild(make("span", "", fileName(n.file)));
      art.appendChild(f);
    }
    if (n.text) art.appendChild(make("p", "note-text", n.text));
    if (n.answer) {
      var r = make("div", "note-answer");
      r.appendChild(make("p", "note-answer-label", "Answer"));
      r.appendChild(make("p", "note-answer-text", n.answer));
      art.appendChild(r);
    }
    return art;
  }

  function paintNotesList(toBottom) {
    if (!panel.ctx) return;
    var list = notesFor(panel.ctx.key);
    var sig = panel.ctx.key + "|" + signature(list);
    if (!toBottom && sig === panel.listSig) return;
    panel.listSig = sig;
    var box = $("notes-list");
    var atEnd = toBottom || box.scrollHeight - box.scrollTop - box.clientHeight < 24;
    box.textContent = "";
    if (!list.length) box.appendChild(make("p", "notes-empty", "No notes here yet."));
    list.forEach(function (n) { box.appendChild(noteElement(n)); });
    if (atEnd) box.scrollTop = box.scrollHeight;
  }

  function placePanel(inLightbox) {
    panel.inLightbox = inLightbox;
    var host = inLightbox ? lightbox.el : document.body;
    if (panel.el.parentNode !== host) host.appendChild(panel.el);
    lightbox.el.classList.toggle("with-notes", inLightbox && panel.open);
    document.body.classList.toggle("notes-open", !inLightbox && panel.open);
    panel.el.hidden = !panel.open;
    updateLightboxNotesButton();
  }

  function openNotes(ctx, inLightbox) {
    saveDraft();
    panel.ctx = ctx;
    panel.open = true;
    placePanel(!!inLightbox);
    paintNotesContext();
    paintNotesList(true);
    loadDraft();
    if (!inLightbox && window.matchMedia("(hover: hover)").matches) $("notes-text").focus({ preventScroll: true });
  }

  function closeNotes() {
    saveDraft();
    panel.open = false;
    placePanel(panel.inLightbox);
  }

  function openNotesFromButton(b) {
    var d = b.dataset;
    openNotes({ key: d.noteKey, file: d.noteFile || null, code: d.noteCode, title: d.noteTitle,
      detail: d.noteDetail, about: d.noteAbout }, false);
  }

  /* The lightbox changed picture: the open panel follows the new one. */
  function syncLightboxNotes() {
    var entry = lightbox.list[lightbox.index];
    if (!entry) return;
    if (panel.open && panel.inLightbox) {
      saveDraft();
      panel.ctx = lightboxContext(entry);
      paintNotesContext();
      paintNotesList(true);
      loadDraft();
    }
    updateLightboxNotesButton();
  }

  function releasePanelFromLightbox() {
    if (!panel.inLightbox) return;
    saveDraft();
    panel.open = false;
    placePanel(false);
  }

  $("lightbox-notes").addEventListener("click", function () {
    if (panel.open && panel.inLightbox) { closeNotes(); panel.lightboxPref = false; }
    else { openNotes(lightboxContext(lightbox.list[lightbox.index]), true); panel.lightboxPref = true; }
  });
  $("notes-close").addEventListener("click", function () {
    closeNotes();
    if (panel.inLightbox) panel.lightboxPref = false;
  });
  Array.prototype.forEach.call(panel.el.querySelectorAll(".notes-vote"), function (b) {
    b.addEventListener("click", function () {
      setVerdict(b.getAttribute("aria-pressed") === "true" ? null : b.dataset.verdict);
      saveDraft();
    });
  });
  $("notes-text").addEventListener("input", saveDraft);
  $("notes-text").addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey)) { ev.preventDefault(); sendNote(); }
  });
  $("notes-form").addEventListener("submit", function (ev) { ev.preventDefault(); sendNote(); });
  $("notes-list").addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-delete]");
    if (b) deleteNote(b.dataset.delete);
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && panel.open && !panel.inLightbox && lightbox.el.hidden) closeNotes();
  });

  // -- network

  function errorMessage(e) {
    return e instanceof TypeError ? "no connection to the server" : (e && e.message) || "unknown error";
  }

  function postJson(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (reply) {
          if (!r.ok) throw new Error(reply.error || "HTTP " + r.status);
          return reply;
        });
      });
  }

  function sendNote() {
    if (panel.sending || DEMO_MODE || !panel.ctx) return;
    var ctx = panel.ctx;
    var text = $("notes-text").value.trim(), verdict = currentVerdict();
    if (!text && !verdict) { showNoteError("Write something or pick OK / Change."); return; }
    panel.sending = true;
    $("notes-send").disabled = true;
    $("notes-send").textContent = "Sending…";
    showNoteError("");
    notesVersion++;
    postJson("/api/notes", { key: ctx.key, file: ctx.file || null, text: text, verdict: verdict })
      .then(function (note) {
        notes.push(note);
        indexNotes();
        delete drafts[ctx.key];
        if (panel.ctx && panel.ctx.key === ctx.key) { $("notes-text").value = ""; setVerdict(null); }
        updateNotesOnPage();
        paintNotesList(true);
      })
      .catch(function (e) { showNoteError("Could not send: " + errorMessage(e) + ". Your text is still here."); })
      .then(function () {
        notesVersion++;
        panel.sending = false;
        $("notes-send").disabled = DEMO_MODE;
        $("notes-send").textContent = "Send";
      });
  }

  function deleteNote(id) {
    if (DEMO_MODE) return;
    notesVersion++;
    postJson("/api/notes/" + encodeURIComponent(id) + "/delete", {})
      .then(function () {
        notes = notes.filter(function (n) { return n.id !== id; });
        indexNotes();
        updateNotesOnPage();
      })
      .catch(function (e) { showNoteError("Could not delete: " + errorMessage(e) + "."); fetchNotes(true); })
      .then(function () { notesVersion++; });
  }

  function applyNotes(list) {
    notes = list;
    indexNotes();
    updateNotesOnPage();
  }

  function fetchNotes(force) {
    if (DEMO_MODE || fetchingNotes) return;
    fetchingNotes = true;
    var version = notesVersion;
    var headers = notesEtag && !force ? { "If-None-Match": notesEtag } : {};
    fetch("/api/notes", { headers: headers, cache: "no-store" }).then(function (r) {
      if (r.status === 304) return null;
      if (!r.ok) throw new Error("HTTP " + r.status);
      var etag = r.headers.get("ETag");
      return r.json().then(function (list) { return { list: list, etag: etag }; });
    }).then(function (res) {
      if (!res || version !== notesVersion) return;   // no changes, or there is already a newer local change
      notesEtag = res.etag;
      applyNotes(res.list);
    }).catch(function () { /* the footer already warns if the server is missing */ })
      .then(function () { fetchingNotes = false; });
  }

  /* Direct link to a note: ?note=shot/p07[&file=shots/storyboard/p07__11.png] */
  function openNoteFromLink() {
    var m = /[?&]note=([^&]+)/.exec(location.search);
    if (!m) return;
    var key = decodeURIComponent(m[1]);
    var f = /[?&]file=([^&]+)/.exec(location.search);
    var file = f ? decodeURIComponent(f[1]) : null;
    var buttons = Array.prototype.filter.call(document.querySelectorAll("[data-note-key]"), function (b) {
      return b.dataset.noteKey === key && (!file || b.dataset.noteFile === file);
    });
    if (!buttons.length || !lightbox.el.hidden) return;
    buttons[0].scrollIntoView({ block: "center" });
    openNotesFromButton(buttons[0]);
  }

  /* Sample notes for ?demo=1; they are never sent. */
  function demoNotes() {
    var list = shots();
    function file(i) { var m = list[i] && shotMedia(list[i]); return m ? m.item.path : null; }
    function ago(min) { return new Date(Date.now() - min * 60000).toISOString(); }
    var out = [];
    if (list[1]) out.push({ id: "d00001", key: "shot/" + list[1].id, file: file(1), text: "The light is too flat; I want a forge-like backlight.",
      verdict: "change", date: ago(95), handled: false, answer: null });
    if (list[2]) {
      out.push({ id: "d00002", key: "shot/" + list[2].id, file: file(2), text: "I like this framing.", verdict: "ok",
        date: ago(300), handled: true, answer: "Great, I am keeping it as the chosen frame." });
    }
    out.push({ id: "d00003", key: "section/storyboard", file: null, text: "The chorus sections need more camera variety.",
      verdict: null, date: ago(40), handled: false, answer: null });
    return out;
  }

  // ------------------------------------------------------------------ refresh cycle

  function apply(fresh) {
    if (DEMO_MODE) demoStoryboard(fresh);
    var first = !data;
    data = fresh;
    keepScroll(function () {
      paintHeader();
      paintNav();
      paintSong();
      paintConcepts();
      paintExperiments();
      paintStoryboard();
      paintEdit();
      paintLog();
    });
    if (DEMO_MODE && first) { notes = demoNotes(); indexNotes(); }
    updateNotesOnPage();
    saveSeen();
    if (!lightbox.el.hidden) {
      var current = lightbox.list[lightbox.index];
      lightbox.list = listForLightbox(lightbox.origin);
      var i = current ? lightbox.list.findIndex(function (x) { return x.item.path === current.item.path; }) : -1;
      if (i >= 0) { lightbox.index = i; $("lightbox-counter").textContent = (i + 1) + " / " + lightbox.list.length; }
    }
    if (first) {
      var initial = /[?&]t=([\d.]+)/.exec(location.search);
      if (initial) { seek(parseFloat(initial[1])); centerTrack(); }
      openFromHash();
      openNoteFromLink();
      if (location.hash && !/^#view=/.test(location.hash)) {
        var target = document.querySelector(location.hash);
        if (target) target.scrollIntoView();
      }
    }
  }

  var fetching = false;
  function fetchStatus() {
    fetchNotes();
    if (fetching) return;
    fetching = true;
    var headers = statusEtag ? { "If-None-Match": statusEtag } : {};
    fetch("/api/status", { headers: headers, cache: "no-store" }).then(function (r) {
      if (r.status === 304) return null;
      if (!r.ok) throw new Error("HTTP " + r.status);
      statusEtag = r.headers.get("ETag");
      return r.json();
    }).then(function (fresh) {
      $("footer-connection").textContent = "";
      if (fresh) apply(fresh);
      else paintUpdated();
    }).catch(function () {
      $("footer-connection").textContent = "No connection to the server; will retry.";
    }).then(function () { fetching = false; });
  }

  window.addEventListener("resize", function () {
    if (data && computeScale() !== pxPerSecond) paintSong();
    updateTime(false);
  });
  document.addEventListener("visibilitychange", function () { if (!document.hidden) fetchStatus(); });
  setInterval(function () { if (!document.hidden) fetchStatus(); }, POLL_INTERVAL_MS);
  fetchStatus();
})();
