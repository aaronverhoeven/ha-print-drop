/* Print Drop: the sidebar page and the dashboard card. No build step, no dependencies. */

const BUSY = ["PREPARE", "SLICING", "RUNNING", "PAUSE"];
const STATES = {
  IDLE: "Ready",
  FINISH: "Finished",
  FAILED: "Stopped",
  PREPARE: "Preparing",
  SLICING: "Preparing",
  RUNNING: "Printing",
  PAUSE: "Paused",
};
const OPTIONS = [
  ["bed_leveling", "Bed leveling", true],
  ["vibration_cali", "Vibration calibration", true],
  ["flow_cali", "Flow calibration", false],
  ["timelapse", "Record a timelapse", false],
];
const SPEEDS = [
  [1, "Silent"],
  [2, "Standard"],
  [3, "Sport"],
  [4, "Ludicrous"],
];
const REACTIONS = {
  pause: "pauses the print",
  stop: "stops the print",
  notify: "leaves the print running",
};
const VERDICTS = { ok: "Looks good", unsure: "Can't tell from this photo", failed: "Looks like it failed" };
const ICONS = {
  file: "M14,2H6A2,2 0 0,0 4,4V20A2,2 0 0,0 6,22H18A2,2 0 0,0 20,20V8L14,2M18,20H6V4H13V9H18V20M12,19L8,15H10.5V12H13.5V15H16L12,19Z",
  close: "M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z",
};

const CSS = `
:host { display: block; min-height: 100%; background: var(--primary-background-color, #fafafa);
  color: var(--primary-text-color, #212121); font-family: var(--ha-font-family-body, Roboto, sans-serif);
  -webkit-font-smoothing: antialiased; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
header { display: flex; align-items: center; gap: 4px; height: var(--header-height, 56px); padding: 0 12px;
  position: sticky; top: 0; z-index: 2; background: var(--app-header-background-color, var(--primary-color));
  color: var(--app-header-text-color, #fff); border-bottom: var(--app-header-border-bottom, none); }
header h1 { font-size: 20px; font-weight: 400; margin: 0 0 0 8px; }
main { max-width: 640px; margin: 0 auto; padding: 16px 16px 40px; display: grid; gap: 16px; }
.card { background: var(--ha-card-background, var(--card-background-color, #fff));
  border: 1px solid var(--ha-card-border-color, var(--divider-color, #e0e0e0));
  border-radius: var(--ha-card-border-radius, 12px); padding: 16px; min-width: 0; }
h2 { font-size: 18px; font-weight: 500; margin: 0; overflow-wrap: anywhere; }
h3 { font-size: 14px; font-weight: 500; margin: 20px 0 8px; }
p { margin: 0; line-height: 1.45; }
.quiet { color: var(--secondary-text-color, #727272); font-size: 14px; }
.row { display: flex; align-items: center; gap: 12px; }
.grow { flex: 1; min-width: 0; }
.between { justify-content: space-between; }
.bar { height: 6px; border-radius: 3px; margin: 12px 0 8px; overflow: hidden;
  background: var(--divider-color, #e0e0e0); }
.bar i { display: block; height: 100%; border-radius: 3px; background: var(--primary-color, #009ac7);
  transition: width .3s; }
.bar.wait i { width: 35% !important; animation: slide 1.4s infinite ease-in-out; }
@keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(300%); } }
@media (prefers-reduced-motion: reduce) { .bar.wait i { animation: none; width: 100% !important; opacity: .5; } }
.drop { display: grid; justify-items: center; gap: 6px; width: 100%; padding: 32px 16px; text-align: center;
  cursor: pointer; border: 2px dashed var(--divider-color, #bdbdbd); font: inherit; color: inherit; }
.drop.over { border-color: var(--primary-color, #009ac7); }
@media (hover: hover) { .drop:hover { border-color: var(--primary-color, #009ac7); } }
.drop svg { width: 40px; height: 40px; color: var(--primary-color, #009ac7); }
.drop strong { font-size: 18px; font-weight: 500; }
svg { width: 24px; height: 24px; fill: currentColor; flex: none; }
button { font: inherit; }
.btn { min-height: 44px; padding: 0 20px; border-radius: 22px; cursor: pointer; font-weight: 500;
  border: 1px solid var(--divider-color, #bdbdbd); background: transparent; color: var(--primary-text-color); }
.btn.main { background: var(--primary-color, #009ac7); border-color: transparent;
  color: var(--text-primary-color, #fff); }
.btn.danger { color: var(--error-color, #db4437); }
.btn.small { min-height: 40px; padding: 0 14px; font-size: 14px; }
.btn:disabled { opacity: .45; cursor: default; }
.icon { width: 44px; height: 44px; display: grid; place-items: center; border: 0; border-radius: 50%;
  background: transparent; color: var(--secondary-text-color); cursor: pointer; margin: -8px -8px -8px 0; flex: none; }
:focus-visible { outline: 2px solid var(--primary-color, #009ac7); outline-offset: 2px; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
.actions .main { flex: 1 1 160px; }
.preview { display: block; width: min(240px, 70%); aspect-ratio: 1; object-fit: contain; margin: 12px auto; }
.plates { display: flex; gap: 8px; overflow-x: auto; padding: 2px; margin-top: 12px; }
.plate { flex: none; width: 88px; padding: 6px; border-radius: 10px; cursor: pointer; background: transparent;
  color: inherit; border: 2px solid var(--divider-color, #e0e0e0); font-size: 13px; }
.plate[aria-pressed="true"] { border-color: var(--primary-color, #009ac7); }
.plate img { display: block; width: 100%; aspect-ratio: 1; object-fit: contain; }
.facts { display: flex; flex-wrap: wrap; justify-content: center; gap: 4px 16px; }
.swatch { width: 28px; height: 28px; border-radius: 50%; flex: none; border: 1px solid rgba(128,128,128,.6); }
.filament { padding: 6px 0; }
.filament .grow { flex: 1 0 auto; }
.filament select { flex: 0 1 230px; min-width: 0; }
select { font: inherit; min-height: 44px; width: 100%; max-width: 230px; text-overflow: ellipsis; padding: 0 10px; border-radius: 8px;
  color: var(--primary-text-color); border: 1px solid var(--divider-color, #bdbdbd);
  background: var(--ha-card-background, var(--card-background-color, #fff)); }
select.bad { border-color: var(--error-color, #db4437); }
label.check { display: flex; align-items: center; gap: 12px; min-height: 44px; cursor: pointer; }
input[type=checkbox] { width: 20px; height: 20px; margin: 0; flex: none; accent-color: var(--primary-color, #009ac7); }
details { margin-top: 12px; }
summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-weight: 500; font-size: 14px; }
summary::before { content: "▸"; width: 20px; }
details[open] summary::before { content: "▾"; }
.note { padding: 12px; border-radius: 8px; margin-top: 12px; line-height: 1.45; font-size: 14px;
  background: color-mix(in srgb, var(--warning-color, #ffa600) 16%, transparent); }
.note.error { background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent); }
.note.good { background: color-mix(in srgb, var(--success-color, #43a047) 16%, transparent); }
.camera { display: block; width: 100%; border-radius: 8px; margin: 8px 0; background: #0002; min-height: 120px; }
.live { cursor: pointer; padding: 0; border: 0; width: 100%; background: none; display: block; }
.temps { display: flex; flex-wrap: wrap; gap: 4px 20px; margin-top: 12px; }
.spools { display: flex; flex-wrap: wrap; gap: 8px 16px; margin-top: 12px; }
.spools .swatch { width: 18px; height: 18px; }
.spools .row { gap: 6px; }
.spools .now { color: var(--primary-text-color); font-weight: 500; }
.files > div { padding: 10px 0; border-top: 1px solid var(--divider-color, #e0e0e0); flex-wrap: wrap; }
.files > div:first-child { border-top: 0; }
.files .grow { flex-basis: 180px; overflow-wrap: anywhere; }
:host(print-drop-card) { min-height: 0; background: none; }
:host(print-drop-card) main { max-width: none; padding: 0; }
`;

/** Make an element. Text always goes in as text, never as HTML. */
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key in el) el[key] = value;
    else el.setAttribute(key, value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

const duration = (minutes) => {
  const m = Math.max(0, Math.round(minutes));
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
};
const size = (bytes) =>
  bytes < 1e6 ? `${Math.max(1, Math.round(bytes / 1e3))} KB` : `${(bytes / 1e6).toFixed(1)} MB`;
const bar = (percent, wait = false) =>
  h("div", { class: wait ? "bar wait" : "bar" }, h("i", { style: `width:${percent}%` }));
const sameType = (a, b) => a.trim().toUpperCase() === b.trim().toUpperCase();

class PrintDropPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._printers = null;
    this._printerId = null;
    this._file = null; // the checked file, as described by Home Assistant
    this._upload = null; // {name, percent} while the phone or computer is sending
    this._error = null;
    this._plan = null;
    this._files = null; // null until asked for
    this._signatures = {};
    this._sent = null; // what the last transfer was asked to do, to retry it
    this._seenJob = false;
    this._resetChoices();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    this._subscribe();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  set panel(_panel) {}

  connectedCallback() {
    if (!this._sections) this._build();
    this._subscribe();
    this._timer = setInterval(() => this._refreshCamera(), 5000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._subscription?.then((stop) => stop()).catch(() => {});
    this._subscription = null;
  }

  _subscribe() {
    if (this._subscription || !this._hass || !this.isConnected) return;
    this._subscription = this._hass.connection.subscribeMessage(
      (event) => this._update(event.printers),
      { type: "print_drop/subscribe" }
    );
    this._subscription.catch((err) => {
      this._subscription = null;
      this._fail(err);
    });
  }

  _call(command, data = {}) {
    return this._hass.connection.sendMessagePromise({ type: `print_drop/${command}`, ...data });
  }

  _fail(err) {
    this._error = err?.message || "Something went wrong. Try again.";
    this._render();
  }

  _resetChoices() {
    this._plate = null;
    this._mapping = {};
    this._external = false;
    this._clear = false;
    this._accept = false;
    this._plan = null;
  }

  get _printer() {
    const printers = this._printers || [];
    return printers.find((p) => p.id === this._printerId) || printers[0] || null;
  }

  _update(printers) {
    this._printers = printers;
    const job = this._printer?.job;
    if (this._sent && job && !job.busy && this._seenJob) {
      // Our transfer ended. Forget the file, unless it may need another try.
      this._seenJob = false;
      if (["sent", "printing", "unconfirmed"].includes(job.phase)) {
        this._discard();
        if (this._files) this._loadFiles();
      } else {
        this._clear = false;
      }
    } else if (job?.busy) {
      this._seenJob = true;
    }
    if (this._file && !this._plan && !this._planning) this._loadPlan();
    this._render();
  }

  // Files

  async _choose(file) {
    if (!file || this._upload) return;
    await this._discard();
    this._error = null;
    this._hideJob = this._jobId(this._printer?.job);
    this._upload = { name: file.name, percent: 0 };
    this._render();
    try {
      this._show(await this._send(file));
    } catch (err) {
      if (!err.aborted) this._error = err.message;
    }
    this._upload = null;
    this._render();
  }

  /** Upload with XMLHttpRequest, because fetch can't report progress. */
  async _send(file) {
    const auth = this._hass.auth;
    if (auth.expired) await auth.refreshAccessToken();
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      this._upload.stop = () => xhr.abort();
      const url = `/api/print_drop/upload?name=${encodeURIComponent(file.name)}`;
      xhr.open("POST", this._hass.hassUrl ? this._hass.hassUrl(url) : url);
      xhr.setRequestHeader("Authorization", `Bearer ${auth.data.access_token}`);
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.upload.onprogress = (event) => {
        if (!event.lengthComputable || !this._upload) return;
        this._upload.percent = Math.floor((event.loaded / event.total) * 100);
        this._render();
      };
      xhr.onload = () => {
        let body = {};
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          /* A proxy answered instead of Home Assistant. */
        }
        if (xhr.status === 200) resolve(body);
        else if (xhr.status === 413)
          reject(new Error("Your remote access refuses files this large. Try again on your home network."));
        else reject(new Error(body.message || `The upload failed (${xhr.status}). Try again.`));
      };
      xhr.onerror = () => reject(new Error("The connection dropped during the upload. Try again."));
      xhr.onabort = () => reject(Object.assign(new Error("Stopped"), { aborted: true }));
      xhr.send(file);
    });
  }

  _show(file) {
    this._resetChoices();
    this._file = file;
    this._plate = file.plates[0].index;
    this._loadPlan();
  }

  async _discard() {
    const file = this._file;
    this._file = null;
    this._sent = null;
    this._resetChoices();
    if (file) await this._call("discard", { file: file.id }).catch(() => {});
  }

  async _loadPlan() {
    const printer = this._printer;
    if (!printer?.connected || !this._file) return;
    const file = this._file;
    const plate = this._plate;
    this._planning = true;
    try {
      const plan = await this._call("plan", { printer: printer.id, file: file.id, plate });
      if (this._file === file && this._plate === plate && this._printer?.id === printer.id) {
        this._plan = plan;
        this._mapping = plan.mapping;
      }
    } catch (err) {
      this._file = err.code === "expired" ? null : this._file;
      this._plan = { mapping: {} };
      this._error = err.message;
    }
    this._planning = false;
    this._render();
  }

  async _loadFiles() {
    const printer = this._printer;
    this._files = { loading: true, list: this._files?.list || [] };
    this._render();
    try {
      const list = await this._call("files", { printer: printer.id });
      this._files = { list };
    } catch (err) {
      this._files = { list: [], error: err.message };
    }
    this._render();
  }

  async _open(entry) {
    await this._discard();
    this._error = null;
    this._files = { ...this._files, opening: entry.path };
    this._render();
    try {
      this._show(await this._call("open", { printer: this._printer.id, path: entry.path }));
      this.shadowRoot.querySelector("main").scrollIntoView({ behavior: "smooth" });
    } catch (err) {
      this._error = err.message;
    }
    this._files = { ...this._files, opening: null };
    this._render();
  }

  async _delete(entry) {
    if (this._files.confirm !== entry.path) {
      this._files = { ...this._files, confirm: entry.path };
      this._render();
      return;
    }
    try {
      await this._call("delete", { printer: this._printer.id, path: entry.path });
    } catch (err) {
      this._error = err.message;
    }
    this._loadFiles();
  }

  // Printing

  _options() {
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem("print-drop-options")) || {};
    } catch {
      /* Private browsing. */
    }
    return Object.fromEntries(OPTIONS.map(([key, , standard]) => [key, saved[key] ?? standard]));
  }

  async _go(start, overwrite = false) {
    const mapping = Object.fromEntries(Object.entries(this._mapping).filter(([, slot]) => slot !== null));
    this._sent = { start };
    this._hideJob = null;
    this._seenJob = false;
    this._error = null;
    try {
      await this._call("send", {
        printer: this._printer.id,
        file: this._file.id,
        start,
        overwrite,
        plate: this._plate,
        plate_clear: this._clear,
        accept_mismatch: this._accept,
        external: this._external,
        options: this._options(),
        ...(this._external ? {} : { mapping }),
      });
    } catch (err) {
      this._sent = null;
      this._fail(err);
    }
  }

  // Page

  _build() {
    let header = null;
    if (!this._isCard) {
      this._menu = document.createElement("ha-menu-button");
      this._menu.hass = this._hass;
      this._menu.narrow = this._narrow;
      header = h("header", {}, this._menu, h("h1", {}, "Print Drop"));
    }
    this._sections = Object.fromEntries(
      ["printer", "error", "controls", "watcher", "job", "work", "files"].map((name) => [name, h("section", { hidden: true })])
    );
    this._input = h("input", {
      type: "file",
      hidden: true,
      // No "accept": Android would gray out .3mf files, because it doesn't know the type.
      onchange: (event) => {
        this._choose(event.target.files[0]);
        event.target.value = "";
      },
    });
    this.shadowRoot.append(
      h("style", {}, CSS),
      ...(header ? [header] : []),
      h("main", {}, Object.values(this._sections), this._input)
    );
    // A file that misses the box must not replace the page.
    for (const type of ["dragover", "drop"]) {
      this.addEventListener(type, (event) => event.preventDefault());
    }
    this._render();
  }

  /** Redraw a section only when what it shows has changed, so open menus stay open. */
  _section(name, shown, draw) {
    const signature = JSON.stringify(shown);
    if (this._signatures[name] === signature) return;
    this._signatures[name] = signature;
    const section = this._sections[name];
    const focused = this.shadowRoot.activeElement?.id;
    const content = draw();
    section.hidden = !content;
    section.replaceChildren(...(content ? [content] : []));
    if (focused) this.shadowRoot.getElementById(focused)?.focus();
  }

  _render() {
    if (!this._sections) return;
    const printer = this._printer;
    const job = printer?.job;
    this._section(
      "printer",
      [
        this._printers?.map((p) => [p.id, p.name]),
        printer && { ...printer, external: 0, job: 0, camera: 0, watcher: 0, light: 0, speed: 0 },
      ],
      () => this._drawPrinter(printer)
    );
    this._section("error", this._error, () =>
      this._error
        ? h(
            "div",
            { class: "card note error row", role: "alert", style: "margin:0" },
            h("p", { class: "grow" }, this._error),
            h("button", { class: "icon", "aria-label": "Dismiss", onclick: () => this._dismiss() }, icon("close"))
          )
        : null
    );
    this._section(
      "controls",
      printer && [
        printer.id,
        printer.connected,
        printer.developer_mode,
        printer.state,
        printer.speed,
        printer.light,
        printer.camera,
        !!this._cameraUrl(printer),
        !!this._file,
        this._confirmStop,
        this._controlling,
      ],
      () => this._drawControls(printer)
    );
    this._section(
      "watcher",
      printer && [printer.id, printer.connected, printer.watcher, this._testing],
      () => this._drawWatcher(printer)
    );
    this._section("job", [job, !!this._file, !!this._sent, this._hideJob, BUSY.includes(printer?.state)], () => this._drawJob(job));
    this._section(
      "work",
      [
        !!printer,
        this._upload && [this._upload.name, this._upload.percent],
        this._file?.id,
        job?.busy,
        this._plate,
        this._plan,
        this._mapping,
        this._external,
        this._clear,
        this._accept,
        this._file && printer && [printer.trays, printer.external, printer.camera, this._blocker(printer)],
      ],
      () => this._drawWork(printer, job)
    );
    this._section("files", [printer?.id, printer?.connected, job?.busy, this._files], () => this._drawFiles(printer, job));
  }

  _dismiss() {
    this._error = null;
    this._render();
  }

  _drawPrinter(printer) {
    if (!this._printers) return h("div", { class: "card quiet" }, "Loading…");
    if (!printer) return h("div", { class: "card" }, "Add your printer under Settings > Devices & services.");
    const active = printer.connected && BUSY.includes(printer.state);
    const facts = [];
    if (active) {
      if (printer.layers) facts.push(`Layer ${printer.layer} of ${printer.layers}`);
      if (printer.minutes_left) facts.push(`${duration(printer.minutes_left)} left`);
    }
    return h(
      "div",
      { class: "card" },
      this._printers.length > 1
        ? h(
            "select",
            { id: "printer", "aria-label": "Printer", style: "margin-bottom:12px", onchange: (e) => this._switch(e.target.value) },
            this._printers.map((p) => h("option", { value: p.id, selected: p.id === printer.id }, p.name))
          )
        : null,
      h(
        "div",
        { class: "row between" },
        h("h2", {}, printer.name),
        h("span", { class: "quiet" }, printer.connected ? (active && printer.stage) || STATES[printer.state] || "Connected" : "Not connected")
      ),
      active
        ? [
            bar(printer.progress || 0),
            h("div", { class: "row between quiet" }, h("span", {}, facts.join(" · ")), h("span", {}, `${printer.progress || 0}%`)),
            printer.current ? h("p", { class: "quiet" }, printer.current) : null,
          ]
        : null,
      printer.connected
        ? h(
            "div",
            { class: "temps quiet" },
            [["Nozzle", printer.nozzle], ["Bed", printer.bed]].map(([name, [now, target]]) =>
              now === null ? null : h("span", {}, `${name} ${now}${target ? ` of ${target}` : ""} °C`)
            )
          )
        : null,
      printer.connected && printer.trays.length
        ? h(
            "div",
            { class: "spools quiet" },
            printer.trays.map((tray) => {
              const now = active && tray.slot === printer.tray_now;
              return h(
                "span",
                { class: now ? "row now" : "row", title: now ? "In use" : "" },
                h("span", { class: "swatch", style: `background:${tray.color}` }),
                `${tray.label} ${tray.type}`
              );
            })
          )
        : null,
      printer.connected && printer.problem
        ? h(
            "div",
            { class: "note error" },
            printer.problem.text
              ? [printer.problem.text, h("div", { class: "quiet" }, `Error ${printer.problem.code}`)]
              : `The printer reports error ${printer.problem.code}. Its screen says what to do.`
          )
        : null,
      printer.connected && printer.card === false
        ? h("div", { class: "note" }, "There is no SD card in the printer.")
        : null,
      printer.connected && printer.developer_mode === false
        ? h(
            "div",
            { class: "note" },
            "Developer Mode is off, so the printer won't start or control prints from here. You can still send files and start them on its screen."
          )
        : null
    );
  }

  async _control(action, value) {
    this._confirmStop = false;
    this._controlling = true;
    this._error = null;
    this._render();
    try {
      await this._call("control", { printer: this._printer.id, action, ...(value === undefined ? {} : { value }) });
    } catch (err) {
      this._error = err.message;
    }
    // The printer needs a moment to report the change.
    setTimeout(() => {
      this._controlling = false;
      this._signatures.controls = null; // put back a choice that the printer didn't take
      this._render();
    }, 1500);
  }

  _askStop() {
    if (this._confirmStop) {
      this._control("stop");
      return;
    }
    this._confirmStop = true;
    clearTimeout(this._stopTimer);
    this._stopTimer = setTimeout(() => {
      this._confirmStop = false;
      this._render();
    }, 5000);
    this._render();
  }

  _drawControls(printer) {
    if (!printer?.connected) return null;
    // While a file is open, the picture is next to the question about the build plate.
    const camera = this._file ? null : this._cameraUrl(printer);
    const allowed = printer.developer_mode !== false;
    const active = allowed && BUSY.includes(printer.state);
    const light = allowed && printer.light !== null;
    if (!camera && !active && !light) return null;
    const off = !!this._controlling;
    return h(
      "div",
      { class: "card" },
      camera
        ? h(
            "button",
            { class: "live", "aria-label": "Open the live video", onclick: () => this._openCamera(printer) },
            h("img", { class: "camera", style: "margin:0", src: camera, alt: "The printer's camera", onerror: (e) => (e.target.hidden = true) })
          )
        : null,
      active || light
        ? h(
            "div",
            { class: "actions", style: camera ? "" : "margin-top:0" },
            !active
              ? null
              : printer.state === "PAUSE"
                ? h("button", { id: "resume", class: "btn main", disabled: off, onclick: () => this._control("resume") }, "Resume")
                : h("button", { id: "pause", class: "btn main", disabled: off || printer.state === "SLICING", onclick: () => this._control("pause") }, "Pause"),
            active
              ? h("button", { id: "stop", class: "btn danger", disabled: off, onclick: () => this._askStop() }, this._confirmStop ? "Tap again to stop" : "Stop")
              : null,
            light
              ? h("button", { id: "light", class: "btn", disabled: off, onclick: () => this._control("light", !printer.light) }, printer.light ? "Light off" : "Light on")
              : null
          )
        : null,
      active && printer.speed && ["RUNNING", "PAUSE"].includes(printer.state)
        ? h(
            "div",
            { class: "row", style: "margin-top:12px" },
            h("label", { class: "grow", for: "speed" }, "Speed"),
            h(
              "select",
              { id: "speed", disabled: off, onchange: (e) => this._control("speed", Number(e.target.value)) },
              SPEEDS.map(([value, name]) => h("option", { value, selected: value === printer.speed }, name))
            )
          )
        : null
    );
  }

  _openCamera(printer) {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId: printer.camera } })
    );
  }

  async _compare(enabled) {
    this._error = null;
    try {
      await this._call("compare", { printer: this._printer.id, enabled });
    } catch (err) {
      this._error = err.message;
    }
    this._signatures.watcher = null;
    this._render();
  }

  async _watch(enabled) {
    this._error = null;
    try {
      await this._call("watch", { printer: this._printer.id, enabled });
    } catch (err) {
      this._error = err.message;
    }
    this._signatures.watcher = null;
    this._render();
  }

  async _testAlert() {
    this._testing = true;
    this._error = null;
    this._render();
    try {
      await this._call("test_alert", { printer: this._printer.id });
    } catch (err) {
      this._error = err.message;
    }
    this._testing = false;
    this._render();
  }

  _drawWatcher(printer) {
    if (!printer) return null;
    const watcher = printer.watcher;
    const last = watcher.last;
    const every = watcher.interval < 60 ? `${watcher.interval} seconds` : watcher.interval === 60 ? "minute" : `${+(watcher.interval / 60).toFixed(1)} minutes`;
    const does = watcher.alerts_only ? "only alerts you for the rest of this print" : REACTIONS[watcher.reaction];
    const about = watcher.missing
      ? "An AI can look at the camera while you print, and pause a print that failed."
      : `Checks a photo ${watcher.by_layer ? "at every new layer" : `every ${every}`} while printing. If the print has failed, it ${does}${watcher.notifies && !watcher.alerts_only ? " and notifies you" : ""}.`;
    return h(
      "div",
      { class: "card" },
      h(
        "label",
        { class: "check", style: "justify-content:space-between" },
        h("h2", {}, "Print watcher"),
        h("input", {
          id: "watch",
          type: "checkbox",
          checked: watcher.enabled,
          disabled: !!watcher.missing && !watcher.enabled,
          onchange: (e) => this._watch(e.target.checked),
        })
      ),
      h("p", { class: "quiet" }, about),
      h(
        "label",
        { class: "check" },
        h("input", {
          id: "compare",
          type: "checkbox",
          checked: watcher.compare,
          onchange: (e) => this._compare(e.target.checked),
        }),
        "Compare with earlier layers"
      ),
      watcher.missing ? h("div", { class: "note" }, watcher.missing) : null,
      watcher.enabled && !watcher.missing && !watcher.notifies
        ? h("div", { class: "note" }, "Nobody is notified yet. Choose a phone in the settings.")
        : null,
      watcher.error
        ? h("div", { class: "note error" }, `The checks aren't working, so nobody is watching this print. ${watcher.error}`)
        : null,
      last
        ? h(
            "div",
            { class: `note ${{ ok: "good", failed: "error" }[last.result] || ""}` },
            h("strong", {}, VERDICTS[last.result]),
            ` at ${new Date(last.time).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}. ${last.reason}`
          )
        : watcher.watching && !watcher.error
          ? h("p", { class: "quiet", style: "margin-top:12px" }, "Waiting for the first check.")
          : null,
      h(
        "div",
        { class: "actions" },
        h("button", { id: "watch-settings", class: "btn small", onclick: () => this._openSettings() }, "Settings"),
        watcher.notifies
          ? h("button", { id: "watch-test", class: "btn small", disabled: !!this._testing, onclick: () => this._testAlert() }, "Send a test alert")
          : null
      )
    );
  }

  _openSettings() {
    history.pushState(null, "", "/config/integrations/integration/print_drop");
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _switch(id) {
    this._printerId = id;
    this._confirmStop = false;
    this._files = null;
    this._plan = null;
    this._sent = null;
    this._accept = false;
    this._clear = false;
    this._loadPlan();
    this._render();
  }

  _jobId(job) {
    return job && `${job.phase}:${job.name}:${job.code}`;
  }

  _drawJob(job) {
    if (!job || job.phase === "cancelled") return null;
    const id = this._jobId(job);
    if (!job.busy && this._hideJob === id) return null;
    // Old news once that print is over.
    if (job.phase === "printing" && !BUSY.includes(this._printer.state)) return null;
    if (job.busy) {
      const sending = job.phase === "sending";
      return h(
        "div",
        { class: "card" },
        h("h2", {}, sending ? "Sending to the printer" : "Starting the print"),
        h("p", { class: "quiet" }, job.name),
        bar(job.percent, !sending || job.percent === 0 || job.percent === 100),
        h(
          "div",
          { class: "row between quiet" },
          h("span", {}, sending ? `${job.percent}%` : "Waiting for the printer"),
          sending
            ? h("button", { class: "btn small", onclick: () => this._call("cancel", { printer: this._printer.id }) }, "Stop")
            : null
        )
      );
    }
    const close = h(
      "button",
      {
        class: "icon",
        "aria-label": "Dismiss",
        onclick: () => {
          this._hideJob = id;
          this._render();
        },
      },
      icon("close")
    );
    if (job.code === "exists" && this._file && this._sent) {
      return h(
        "div",
        { class: "card" },
        h("p", {}, job.error),
        h(
          "div",
          { class: "actions" },
          h(
            "button",
            {
              class: "btn main",
              onclick: () => {
                // The plate was confirmed for this same request a moment ago.
                this._clear = this._sent.start;
                this._go(this._sent.start, true);
              },
            },
            "Replace it"
          ),
          h("button", { class: "btn", onclick: () => close.click() }, "Keep the old one")
        )
      );
    }
    const text = {
      sent: `${job.name} is on the printer's SD card.`,
      printing: `The print has started: ${job.name}`,
      unconfirmed: `${job.name} was sent, but the printer didn't confirm that it started. Check the printer before you try again.`,
      failed: job.error,
    }[job.phase];
    const kind = { sent: "good", printing: "good", failed: "error" }[job.phase] || "";
    return h(
      "div",
      { class: `card note row ${kind}`, style: "margin:0", role: "status" },
      h("p", { class: "grow" }, text),
      close
    );
  }

  _drawWork(printer, job) {
    if (!printer) return null;
    if (this._upload) {
      const done = this._upload.percent >= 100;
      return h(
        "div",
        { class: "card" },
        h("h2", {}, done ? "Checking the file" : "Uploading to Home Assistant"),
        h("p", { class: "quiet" }, this._upload.name),
        bar(this._upload.percent, done),
        h(
          "div",
          { class: "row between quiet" },
          h("span", {}, done ? "" : `${this._upload.percent}%`),
          h("button", { class: "btn small", onclick: () => this._upload?.stop?.() }, "Stop")
        )
      );
    }
    if (job?.busy) return null;
    if (this._file) return this._drawFile(printer);
    const drop = h(
      "button",
      {
        class: "card drop",
        onclick: () => this._input.click(),
        ondragover: () => drop.classList.add("over"),
        ondragleave: () => drop.classList.remove("over"),
        ondrop: (event) => {
          drop.classList.remove("over");
          this._choose(event.dataTransfer.files[0]);
        },
      },
      icon("file"),
      h("strong", {}, "Choose a sliced file"),
      h("span", { class: "quiet" }, "A .gcode.3mf from Bambu Studio or OrcaSlicer. STL files and unsliced projects can't be printed.")
    );
    return drop;
  }

  /** Why the print can't start right now, apart from choices on this page. */
  _blocker(printer) {
    if (!printer.connected) return "The printer isn't connected.";
    if (printer.developer_mode === false) return "Starting from here needs Developer Mode.";
    if (BUSY.includes(printer.state)) return "The printer is busy. You can send the file now and print it later.";
    return null;
  }

  _drawFile(printer) {
    const file = this._file;
    const plate = file.plates.find((p) => p.index === this._plate);
    const local = file.on_printer === printer.id;
    const slots = Object.fromEntries(printer.trays.map((t) => [t.slot, t]));
    const canExternal = plate.filaments.length <= 1;
    const missing = !this._external && plate.filaments.some((f) => !slots[this._mapping[f.id]]);
    const wrong = plate.filaments.some((f) => {
      const tray = this._external ? null : slots[this._mapping[f.id]];
      return tray && !sameType(tray.type, f.type);
    });
    const model = this._plan?.model_mismatch;
    const blocker = this._blocker(printer);
    const facts = [
      plate.seconds ? duration(plate.seconds / 60) : null,
      plate.grams ? `${plate.grams.toFixed(1)} g` : null,
      plate.nozzle ? `${plate.nozzle} mm nozzle` : null,
      plate.bed_type ? plate.bed_type.replaceAll("_", " ") : null,
    ].filter(Boolean);
    const set = (change) => {
      Object.assign(this, change);
      this._render();
    };

    const plates =
      file.plates.length > 1
        ? h(
            "div",
            { class: "plates" },
            file.plates.map((p) =>
              h(
                "button",
                {
                  class: "plate",
                  "aria-pressed": String(p.index === this._plate),
                  onclick: () => {
                    this._resetChoices();
                    this._plate = p.index;
                    this._loadPlan();
                    this._render();
                  },
                },
                p.thumbnail ? h("img", { src: p.thumbnail, alt: "" }) : null,
                `Plate ${p.index}`
              )
            )
          )
        : null;

    const filaments = plate.filaments.map((f) => {
      const chosen = this._external ? "external" : slots[this._mapping[f.id]] ? String(this._mapping[f.id]) : "";
      const tray = slots[chosen];
      return h(
        "div",
        { class: "row filament" },
        h("span", { class: "swatch", style: `background:${f.color}` }),
        h("div", { class: "grow" }, h("div", {}, f.type), f.grams ? h("div", { class: "quiet" }, `${f.grams.toFixed(1)} g`) : null),
        tray ? h("span", { class: "swatch", style: `background:${tray.color}` }) : null,
        h(
          "select",
          {
            id: `filament-${f.id}`,
            "aria-label": `Spool for ${f.type}`,
            class: chosen === "" || (tray && !sameType(tray.type, f.type)) ? "bad" : "",
            onchange: (event) => {
              const value = event.target.value;
              set({
                _external: value === "external",
                _accept: false,
                _mapping: { ...this._mapping, [f.id]: value === "external" || value === "" ? null : Number(value) },
              });
            },
          },
          h("option", { value: "", selected: chosen === "" }, "Choose a spool"),
          printer.trays.map((t) =>
            h("option", { value: String(t.slot), selected: chosen === String(t.slot) }, `${t.label}: ${t.name}${t.remain ? ` (${t.remain}%)` : ""}`)
          ),
          canExternal ? h("option", { value: "external", selected: this._external }, "External spool") : null
        )
      );
    });

    const saved = this._options();
    const check = (id, text, checked, onchange) =>
      h("label", { class: "check" }, h("input", { id, type: "checkbox", checked, onchange: (e) => onchange(e.target.checked) }), h("span", {}, text));
    const camera = this._cameraUrl(printer);
    const ready = !blocker && !missing && this._clear && (this._accept || (!wrong && !model));

    return h(
      "div",
      { class: "card" },
      h(
        "div",
        { class: "row" },
        h("h2", { class: "grow" }, file.name),
        h("button", { class: "icon", "aria-label": "Close this file", onclick: () => this._discard().then(() => this._render()) }, icon("close"))
      ),
      plates,
      plate.thumbnail ? h("img", { class: "preview", src: plate.thumbnail, alt: `Preview of plate ${plate.index}` }) : null,
      h("div", { class: "facts quiet" }, facts.map((fact) => h("span", {}, fact))),
      filaments.length ? [h("h3", {}, "Filament"), filaments] : null,
      model
        ? h("div", { class: "note error" }, `This file was sliced for ${model}. Printing it on ${printer.model} can damage the printer. Slice it again for ${printer.model}.`)
        : null,
      wrong ? h("div", { class: "note error" }, "A chosen spool is a different material than the file was sliced for.") : null,
      (model || wrong) && !blocker
        ? check("accept", "Print it anyway", this._accept, (value) => set({ _accept: value }))
        : null,
      blocker
        ? h("div", { class: "note" }, blocker)
        : [
            h(
              "details",
              { open: this._optionsOpen || false, ontoggle: (event) => (this._optionsOpen = event.target.open) },
              h("summary", {}, "Print options"),
              OPTIONS.map(([key, text]) =>
                check(`option-${key}`, text, saved[key], (value) => {
                  try {
                    localStorage.setItem("print-drop-options", JSON.stringify({ ...this._options(), [key]: value }));
                  } catch {
                    /* Private browsing. */
                  }
                })
              )
            ),
            camera ? h("img", { class: "camera", src: camera, alt: "The printer's camera", onerror: (e) => (e.target.hidden = true) }) : null,
            check("clear", "The build plate is empty", this._clear, (value) => set({ _clear: value })),
          ],
      h(
        "div",
        { class: "actions" },
        blocker ? null : h("button", { class: "btn main", disabled: !ready, onclick: () => this._go(true) }, "Print"),
        local ? null : h("button", { class: blocker ? "btn main" : "btn", onclick: () => this._go(false) }, blocker ? "Send to printer" : "Only send")
      )
    );
  }

  _cameraUrl(printer) {
    const entity = printer.camera && this._hass.states[printer.camera];
    if (!entity || entity.state === "unavailable" || !entity.attributes.entity_picture) return null;
    const url = `${entity.attributes.entity_picture}&time=${Date.now()}`;
    return this._hass.hassUrl ? this._hass.hassUrl(url) : url;
  }

  _refreshCamera() {
    const image = this.shadowRoot.querySelector(".camera");
    // A slow connection gets fewer pictures instead of none.
    if (image && !image.complete) return;
    if (!image || document.hidden || !this._printer) return;
    const url = this._cameraUrl(this._printer);
    if (url) {
      image.hidden = false;
      image.src = url;
    }
  }

  _drawFiles(printer, job) {
    if (!printer) return null;
    const files = this._files;
    const head = (text, action) => h("div", { class: "row between" }, h("h2", {}, "On the SD card"), h("button", { class: "btn small", disabled: !!job?.busy || !!files?.loading, onclick: action }, text));
    if (!files) return h("div", { class: "card" }, head("Show files", () => this._loadFiles()));
    return h(
      "div",
      { class: "card" },
      head(files.loading ? "Loading…" : "Refresh", () => this._loadFiles()),
      files.error ? h("div", { class: "note error" }, files.error) : null,
      !files.loading && !files.error && !files.list.length ? h("p", { class: "quiet" }, "No sliced files yet.") : null,
      h(
        "div",
        { class: "files" },
        files.list.map((entry) =>
          h(
            "div",
            { class: "row" },
            h("div", { class: "grow" }, h("div", {}, entry.name), h("div", { class: "quiet" }, `${size(entry.size)} · ${entry.modified}`)),
            h("button", { class: "btn small", disabled: !!files.opening || !!job?.busy, onclick: () => this._open(entry) }, files.opening === entry.path ? "Opening…" : "Open"),
            h("button", { class: "btn small danger", disabled: !!files.opening || !!job?.busy, onclick: () => this._delete(entry) }, files.confirm === entry.path ? "Delete for good?" : "Delete")
          )
        )
      )
    );
  }
}

if (!customElements.get("print-drop-panel")) customElements.define("print-drop-panel", PrintDropPanel);

/** The same page as a dashboard card, without the header. */
class PrintDropCard extends PrintDropPanel {
  get _isCard() {
    return true;
  }

  setConfig(_config) {}

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: "full" };
  }

  static getStubConfig() {
    return {};
  }
}

if (!customElements.get("print-drop-card")) {
  customElements.define("print-drop-card", PrintDropCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "print-drop-card",
    name: "Print Drop",
    description: "Send files to your Bambu Lab printer and follow the print. For administrators.",
  });
}
