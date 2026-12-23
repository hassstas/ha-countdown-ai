class CountdownAiCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("countdown-ai-card-editor");
  }

  static getStubConfig() {
    const d = new Date();
    d.setDate(d.getDate() + 30);
    return {
      id: "main",
      title: "Обратный отсчёт",
      date: d.toISOString().slice(0, 10),
      prompt: "cozy mountain house at winter sunset, digital painting",
      rows: 4,
      add_days_to_prompt: true,
      refresh_daily: true,
      click_to_regenerate: true,
      click_cooldown: 30,
    };
  }

  setConfig(config) {
    if (!config.date) throw new Error("Укажите date (YYYY-MM-DD)");
    if (!config.prompt) throw new Error("Укажите prompt");
    this._config = {
      id: "main",
      rows: 4,
      add_days_to_prompt: true,
      refresh_daily: true,
      click_to_regenerate: true,
      click_cooldown: 30,
      ...config,
      title: config.title === undefined ? "Обратный отсчёт" : config.title,
    };
    this._built = false;
    if (this._hass) this._build();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._built && this._config) this._build();
  }

  _rows() {
    const r = Number(this._config.rows);
    return Number.isFinite(r) && r > 0 ? r : 0;
  }

  getCardSize() { return this._rows() || 4; }

  getGridOptions() {
    return { columns: 12, rows: this._rows() || 4, min_rows: 1 };
  }

  _daysLeft() {
    const [y, m, d] = this._config.date.split("-").map(Number);
    const target = new Date(y, m - 1, d);
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    return Math.round((target - today) / 86400000);
  }

  _plural(n) {
    const a = Math.abs(n) % 100, b = a % 10;
    if (a > 10 && a < 20) return "дней";
    if (b > 1 && b < 5) return "дня";
    if (b === 1) return "день";
    return "дней";
  }

  _buildPrompt() {
    const c = this._config;
    const n = this._daysLeft();
    const values = { days: Math.abs(n), date: c.date };
    let prompt = c.prompt;
    const hasPlaceholder = /\{(days|date)\}/.test(prompt);
    prompt = prompt.replace(/\{(days|date)\}/g, (_, k) => values[k]);
    if (!hasPlaceholder && c.add_days_to_prompt !== false) {
      prompt += n === 0
        ? ', big bold text "TODAY"'
        : `, big bold text "${Math.abs(n)}"`;
    }
    return prompt;
  }

  _names() {
    const c = this._config;
    const prompt = this._buildPrompt();
    const src = [prompt, c.model || "", c.width || "", c.height || "", c.steps || ""].join("|")
      + (c.refresh_daily ? "|" + new Date().toISOString().slice(0, 10) : "");
    let h = 5381;
    for (let i = 0; i < src.length; i++) h = ((h * 33) ^ src.charCodeAt(i)) >>> 0;
    const id = String(c.id).replace(/[^A-Za-z0-9_-]/g, "") || "main";
    const prefix = `countdown_${id}`;
    return { prompt, prefix, name: `${prefix}_${h.toString(36)}` };
  }

  _setStatus(el, text) {
    if (!el) return;
    el.textContent = text;
    el.style.display = text ? "block" : "none";
  }

  _setLoading(on) {
    const loader = this.querySelector("#loader");
    if (loader) loader.style.display = on ? "flex" : "none";
  }

  _resolve() {
    const { prompt, prefix, name } = this._names();
    const saved = localStorage.getItem("countdown-ai-name:" + name);
    return { prompt, prefix, base: name, name: saved || name };
  }

  async _generate(img, status, info, name) {
    if (this._busy) return false;
    this._busy = true;
    this._setLoading(true);
    this._setStatus(status, "Генерирую картинку…");
    try {
      const c = this._config;
      const data = { name, prefix: info.prefix, prompt: info.prompt };
      if (c.model) data.model = c.model;
      if (c.width) data.width = Number(c.width);
      if (c.height) data.height = Number(c.height);
      if (c.steps) data.steps = Number(c.steps);
      await this._hass.callService("countdown_ai", "generate", data);

      const src = `/countdown_ai_images/${name}.jpg?t=${Date.now()}`;
      await new Promise((ok, fail) => {
        const t = new Image();
        t.onload = ok;
        t.onerror = () => fail(new Error("файл не найден (см. лог HA)"));
        t.src = src;
      });
      img.src = src;
      this._setStatus(status, "");
      return true;
    } catch (e) {
      this._setStatus(status, "Ошибка: " + (e.message || e));
      return false;
    } finally {
      this._busy = false;
      this._setLoading(false);
    }
  }

  _loadImage(img, status) {
    const info = this._resolve();
    img.onerror = () => {
      img.onerror = null;
      this._generate(img, status, info, info.name);
    };
    img.src = `/countdown_ai_images/${info.name}.jpg`;
  }

  async _regenerate(img, status) {
    if (this._busy) return;
    const info = this._resolve();

    const cooldown = Number(this._config.click_cooldown ?? 30) * 1000;
    const key = "countdown-ai-last:" + info.prefix;
    const left = cooldown - (Date.now() - Number(localStorage.getItem(key) || 0));
    if (left > 0) {
      this._setStatus(status, `Подождите ${Math.ceil(left / 1000)} с`);
      clearTimeout(this._stTimer);
      this._stTimer = setTimeout(() => this._setStatus(status, ""), 2500);
      return;
    }
    localStorage.setItem(key, String(Date.now()));

    const name = `${info.base}_r${Date.now().toString(36)}`;
    const ok = await this._generate(img, status, info, name);
    if (ok) localStorage.setItem("countdown-ai-name:" + info.base, name);
  }

  _build() {
    this._built = true;
    const c = this._config;
    const n = this._daysLeft();
    const values = { days: Math.abs(n), date: c.date };
    let text = c.title;
    // if (n > 0) text = `${n} ${this._plural(n)}`;
    // else if (n === 0) text = "Сегодня!";
    // else text = `Прошло ${-n} ${this._plural(n)}`;
    // text = `Сегодня пьём чай номер ${n}`


    // const hasPlaceholder = /\{(days|date)\}/.test(text);
    text = text.replace(/\{(days|date)\}/g, (_, k) => values[k]);
    // if (!hasPlaceholder) {
    //   prompt += n === 0
    //     ? ', big bold text "TODAY"'
    //     : `, big bold text "${Math.abs(n)}"`;
    // }

    const esc = (s) => String(s).replace(/[&<>"]/g, (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));

    const rows = this._rows();
    const sizeStyle = rows
      ? `height:${rows * 56 + (rows - 1) * 8}px;`
      : "aspect-ratio:16 / 9;";

    const title = String(c.title || "").trim();
    const titleHtml = title
      ? `<div style="position:absolute;top:0;left:0;right:0;padding:12px 16px 28px;
           background:linear-gradient(rgba(0,0,0,.65),transparent);color:#fff;
           font-size:1.2em;font-weight:500;text-shadow:0 1px 3px rgba(0,0,0,.6);">
           ${esc(title)}</div>`
      : "";

    this.innerHTML = `
      <ha-card style="overflow:hidden;">
        <div id="wrap" style="position:relative;${sizeStyle}background:#222;">
          <img id="pic" style="width:100%;height:100%;display:block;object-fit:cover;">
          <style>@keyframes cdai-spin{to{transform:rotate(360deg)}}</style>
          <div id="loader" style="display:none;position:absolute;inset:0;align-items:center;
            justify-content:center;background:rgba(0,0,0,.35);pointer-events:none;">
            <div style="width:44px;height:44px;border:4px solid rgba(255,255,255,.3);
              border-top-color:#fff;border-radius:50%;animation:cdai-spin 1s linear infinite;"></div>
          </div>
          ${titleHtml}
          <div id="status" style="display:none;position:absolute;top:${title ? 44 : 8}px;
            left:16px;right:16px;font-size:.8em;color:#fff;opacity:.85;
            text-shadow:0 1px 3px rgba(0,0,0,.8);"></div>
          <div style="position:absolute;left:0;right:0;bottom:0;padding:28px 16px 16px;
            background:linear-gradient(transparent,rgba(0,0,0,.75));color:#fff;">
            <div style="font-size:1.6em;font-weight:700;line-height:1.1">${esc(text)}</div>
          </div>
        </div>
      </ha-card>`;

    const img = this.querySelector("#pic");
    const status = this.querySelector("#status");
    this._setLoading(!!this._busy);

    if (c.click_to_regenerate !== false) {
      const wrap = this.querySelector("#wrap");
      wrap.style.cursor = "pointer";
      wrap.title = "Нажмите, чтобы сгенерировать новую картинку";
      wrap.onclick = () => this._regenerate(img, status);
    }

    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._loadImage(img, status), 1500);
  }

  disconnectedCallback() {
    clearTimeout(this._timer);
    clearTimeout(this._stTimer);
  }
}

class CountdownAiCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._form) this._form.hass = hass;
  }

  _schema() {
    return [
      { name: "id", selector: { text: {} } },
      { name: "title", selector: { text: {} } },
      { name: "date", required: true, selector: { date: {} } },
      { name: "prompt", required: true, selector: { text: { multiline: true } } },
      { name: "rows", selector: { number: { min: 0, max: 20, step: 1, mode: "box" } } },
      { name: "add_days_to_prompt", selector: { boolean: {} } },
      { name: "refresh_daily", selector: { boolean: {} } },
      { name: "click_to_regenerate", selector: { boolean: {} } },
      {
        name: "click_cooldown",
        selector: { number: { min: 0, max: 3600, step: 5, mode: "box", unit_of_measurement: "с" } },
      },
    ];
  }

  _labels = {
    id: "ID карточки (латиница, уникальный)",
    title: "Заголовок поверх картинки (пусто — скрыть)",
    date: "Целевая дата",
    prompt: "Промпт ({days}, {date}, {label}), лучше на английском",
    rows: "Высота в строках (0 — авто, 16:9)",
    add_days_to_prompt: "Автоматически добавлять число в промпт",
    refresh_daily: "Новая картинка каждый день",
    click_to_regenerate: "Менять картинку по клику",
    click_cooldown: "Пауза между кликами, с (0 — без ограничения)",
  };

  _render() {
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) => this._labels[s.name] || s.name;
      this._form.addEventListener("value-changed", (ev) => {
        ev.stopPropagation();
        const config = { ...this._config, ...ev.detail.value };
        if (config.title === undefined) config.title = "";
        Object.keys(config).forEach((k) => {
          if (k !== "title" && (config[k] === "" || config[k] === undefined)) delete config[k];
        });
        this._config = config;
        this.dispatchEvent(new CustomEvent("config-changed", {
          detail: { config },
          bubbles: true,
          composed: true,
        }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = this._schema();
    this._form.data = this._config;
  }
}

if (!customElements.get("countdown-ai-card"))
  customElements.define("countdown-ai-card", CountdownAiCard);
if (!customElements.get("countdown-ai-card-editor"))
  customElements.define("countdown-ai-card-editor", CountdownAiCardEditor);

window.customCards = window.customCards || [];
window.customCards.push({
  type: "countdown-ai-card",
  name: "Countdown AI Card",
  description: "Отсчёт дней и AI-картинка через Cloudflare Workers AI",
  preview: false,
});