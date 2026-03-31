/**
 * Modern Psalmists Music Player
 * Drop-in floating music player for the ericzosso.com ecosystem.
 *
 * Usage (any webpage):
 *   <script src="https://yourcdn.com/music-player.js"
 *     data-playlist='[
 *       {"title":"Song Name","src":"https://drive.google.com/uc?export=download&id=FILE_ID"},
 *       {"title":"Another Song","src":"https://drive.google.com/uc?export=download&id=FILE_ID2"}
 *     ]'>
 *   </script>
 *
 * Or load playlist from a JSON URL:
 *   <script src="music-player.js" data-playlist-url="/playlist.json"></script>
 *
 * Playlist JSON format: [{"title":"Song Name","src":"audio-url"}, ...]
 */
(function () {
  "use strict";

  const SCRIPT = document.currentScript;

  // ── Playlist loading ────────────────────────────────────────────────
  function loadPlaylist(cb) {
    const inline = SCRIPT.getAttribute("data-playlist");
    if (inline) return cb(JSON.parse(inline));

    const url = SCRIPT.getAttribute("data-playlist-url");
    if (url) {
      return fetch(url)
        .then((r) => r.json())
        .then(cb);
    }
    // Fallback: empty playlist — user can call MusicPlayer.load([...]) later
    cb([]);
  }

  // ── Styles ──────────────────────────────────────────────────────────
  const CSS = `
    #mp-widget{position:fixed;bottom:20px;right:20px;z-index:99999;
      font-family:-apple-system,system-ui,sans-serif;font-size:14px;
      background:#1a1a2e;color:#e0e0e0;border-radius:12px;
      box-shadow:0 4px 24px rgba(0,0,0,.4);overflow:hidden;
      width:300px;transition:all .3s ease;user-select:none}
    #mp-widget.mp-collapsed{width:56px;height:56px;border-radius:50%;cursor:pointer}
    #mp-widget.mp-collapsed #mp-body{display:none}
    #mp-widget.mp-collapsed #mp-header span,
    #mp-widget.mp-collapsed #mp-header button.mp-close{display:none}
    #mp-header{display:flex;align-items:center;justify-content:space-between;
      padding:10px 14px;background:#16213e;cursor:grab}
    #mp-header svg{width:20px;height:20px;fill:#e94560;flex-shrink:0}
    #mp-header span{flex:1;margin:0 10px;font-weight:600;font-size:13px;
      white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    button.mp-close{background:none;border:none;color:#888;font-size:18px;
      cursor:pointer;padding:0 2px;line-height:1}
    button.mp-close:hover{color:#e94560}
    #mp-body{padding:10px 14px 14px}
    #mp-progress-wrap{width:100%;height:4px;background:#333;border-radius:2px;
      cursor:pointer;margin-bottom:10px}
    #mp-progress{height:100%;background:#e94560;border-radius:2px;width:0%;
      transition:width .2s linear}
    #mp-time{display:flex;justify-content:space-between;font-size:11px;
      color:#888;margin-bottom:8px}
    #mp-controls{display:flex;align-items:center;justify-content:center;gap:18px}
    #mp-controls button{background:none;border:none;color:#e0e0e0;
      cursor:pointer;padding:4px;display:flex;align-items:center}
    #mp-controls button:hover{color:#e94560}
    #mp-controls button svg{width:22px;height:22px;fill:currentColor}
    #mp-controls button.mp-play-btn svg{width:28px;height:28px}
    #mp-track-title{font-size:12px;color:#aaa;text-align:center;
      margin-bottom:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    #mp-volume-wrap{display:flex;align-items:center;gap:6px;margin-top:6px}
    #mp-volume-wrap svg{width:16px;height:16px;fill:#888;flex-shrink:0}
    #mp-volume{-webkit-appearance:none;appearance:none;width:100%;height:3px;
      background:#333;border-radius:2px;outline:none}
    #mp-volume::-webkit-slider-thumb{-webkit-appearance:none;width:12px;
      height:12px;border-radius:50%;background:#e94560;cursor:pointer}
  `;

  // ── SVG icons ───────────────────────────────────────────────────────
  const ICONS = {
    note: '<svg viewBox="0 0 24 24"><path d="M12 3v10.55A4 4 0 1 0 14 17V7h4V3h-6z"/></svg>',
    play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>',
    pause:
      '<svg viewBox="0 0 24 24"><path d="M6 19h4V5H6zm8-14v14h4V5z"/></svg>',
    prev: '<svg viewBox="0 0 24 24"><path d="M6 6h2v12H6zm3.5 6 8.5 6V6z"/></svg>',
    next: '<svg viewBox="0 0 24 24"><path d="M6 18l8.5-6L6 6v12zm2 0V6l6.5 6L8 18zM16 6v12h2V6z"/></svg>',
    vol: '<svg viewBox="0 0 24 24"><path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3A4.5 4.5 0 0 0 14 8.3v7.4a4.5 4.5 0 0 0 2.5-3.7z"/></svg>',
  };

  // ── Build DOM ───────────────────────────────────────────────────────
  function build(playlist) {
    const style = document.createElement("style");
    style.textContent = CSS;
    document.head.appendChild(style);

    const widget = document.createElement("div");
    widget.id = "mp-widget";
    widget.innerHTML = `
      <div id="mp-header">
        ${ICONS.note}
        <span>Modern Psalmists</span>
        <button class="mp-close" title="Minimize">&minus;</button>
      </div>
      <div id="mp-body">
        <div id="mp-track-title">No track loaded</div>
        <div id="mp-progress-wrap"><div id="mp-progress"></div></div>
        <div id="mp-time"><span id="mp-cur">0:00</span><span id="mp-dur">0:00</span></div>
        <div id="mp-controls">
          <button class="mp-prev-btn" title="Previous">${ICONS.prev}</button>
          <button class="mp-play-btn" title="Play">${ICONS.play}</button>
          <button class="mp-next-btn" title="Next">${ICONS.next}</button>
        </div>
        <div id="mp-volume-wrap">
          ${ICONS.vol}
          <input type="range" id="mp-volume" min="0" max="1" step="0.05" value="0.7">
        </div>
      </div>`;
    document.body.appendChild(widget);

    return init(widget, playlist);
  }

  // ── Player logic ────────────────────────────────────────────────────
  function init(widget, playlist) {
    const audio = new Audio();
    audio.volume = 0.7;
    let idx = 0;

    const $ = (s) => widget.querySelector(s);
    const title = $("#mp-track-title");
    const progress = $("#mp-progress");
    const progressWrap = $("#mp-progress-wrap");
    const curTime = $("#mp-cur");
    const durTime = $("#mp-dur");
    const playBtn = $(".mp-play-btn");
    const volSlider = $("#mp-volume");

    function fmt(s) {
      if (isNaN(s)) return "0:00";
      const m = Math.floor(s / 60);
      const sec = Math.floor(s % 60);
      return m + ":" + (sec < 10 ? "0" : "") + sec;
    }

    function loadTrack(i) {
      if (!playlist.length) return;
      idx = ((i % playlist.length) + playlist.length) % playlist.length;
      const track = playlist[idx];
      audio.src = track.src;
      title.textContent = track.title || "Track " + (idx + 1);
      progress.style.width = "0%";
      curTime.textContent = "0:00";
      durTime.textContent = "0:00";
    }

    function togglePlay() {
      if (!playlist.length) return;
      if (audio.paused) {
        audio.play();
        playBtn.innerHTML = ICONS.pause;
      } else {
        audio.pause();
        playBtn.innerHTML = ICONS.play;
      }
    }

    // Events
    audio.addEventListener("timeupdate", () => {
      if (audio.duration) {
        progress.style.width = (audio.currentTime / audio.duration) * 100 + "%";
        curTime.textContent = fmt(audio.currentTime);
      }
    });
    audio.addEventListener("loadedmetadata", () => {
      durTime.textContent = fmt(audio.duration);
    });
    audio.addEventListener("ended", () => {
      loadTrack(idx + 1);
      audio.play();
    });

    progressWrap.addEventListener("click", (e) => {
      if (audio.duration) {
        audio.currentTime =
          (e.offsetX / progressWrap.offsetWidth) * audio.duration;
      }
    });

    playBtn.addEventListener("click", togglePlay);
    $(".mp-prev-btn").addEventListener("click", () => {
      loadTrack(idx - 1);
      audio.play();
      playBtn.innerHTML = ICONS.pause;
    });
    $(".mp-next-btn").addEventListener("click", () => {
      loadTrack(idx + 1);
      audio.play();
      playBtn.innerHTML = ICONS.pause;
    });
    volSlider.addEventListener("input", () => {
      audio.volume = volSlider.value;
    });

    // Collapse / expand
    $(".mp-close").addEventListener("click", (e) => {
      e.stopPropagation();
      widget.classList.add("mp-collapsed");
    });
    widget.addEventListener("click", (e) => {
      if (widget.classList.contains("mp-collapsed")) {
        widget.classList.remove("mp-collapsed");
      }
    });

    // Dragging
    let drag = false, dx, dy;
    const header = $("#mp-header");
    header.addEventListener("mousedown", (e) => {
      if (widget.classList.contains("mp-collapsed")) return;
      drag = true;
      dx = e.clientX - widget.offsetLeft;
      dy = e.clientY - widget.offsetTop;
      header.style.cursor = "grabbing";
    });
    document.addEventListener("mousemove", (e) => {
      if (!drag) return;
      widget.style.left = (e.clientX - dx) + "px";
      widget.style.top = (e.clientY - dy) + "px";
      widget.style.right = "auto";
      widget.style.bottom = "auto";
    });
    document.addEventListener("mouseup", () => {
      drag = false;
      header.style.cursor = "grab";
    });

    // Load first track
    if (playlist.length) loadTrack(0);

    // Public API
    window.MusicPlayer = {
      play: togglePlay,
      next: () => { loadTrack(idx + 1); audio.play(); playBtn.innerHTML = ICONS.pause; },
      prev: () => { loadTrack(idx - 1); audio.play(); playBtn.innerHTML = ICONS.pause; },
      load: (newPlaylist) => { playlist = newPlaylist; loadTrack(0); },
    };
  }

  // ── Boot ────────────────────────────────────────────────────────────
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => loadPlaylist(build));
  } else {
    loadPlaylist(build);
  }
})();
