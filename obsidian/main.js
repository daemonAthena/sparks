const {
  Plugin,
  ItemView,
  Notice,
  Setting,
  PluginSettingTab,
  Modal,
  setIcon,
  MarkdownRenderer,
} = require("obsidian");
const { exec } = require("child_process");
const fs = require("fs");
const path = require("path");

const VIEW_TYPE = "sparks-pane";

const DEFAULT_SETTINGS = {
  sparksCmd: "/home/lilith/.local/bin/sparks",
  canonVault: "",
  mapData: "",
  discordUserId: "361276338474057731", // remembered, but NOT a settings-tab entry
  days: "7",
  grep: "",
  modelApi: "",
};

function vaultPath(app) {
  const a = app.vault.adapter;
  if (typeof a.getBasePath === "function") return a.getBasePath();
  return a.basePath;
}

function shq(s) {
  return "'" + String(s).replace(/'/g, "'\\''") + "'";
}

function splitList(s) {
  return String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
}

function voicesDir() {
  return process.env.SPARKS_VOICES_DIR ||
    path.join(process.env.HOME, ".local", "share", "sparks", "voices");
}
function voicePath(name) {
  return path.join(voicesDir(), name + ".md");
}
function listVoices() {
  try {
    return fs.readdirSync(voicesDir())
      .filter((f) => f.endsWith(".md"))
      .map((f) => f.slice(0, -3))
      .sort();
  } catch (e) {
    return [];
  }
}
function readVoice(name) {
  try { return fs.readFileSync(voicePath(name), "utf8"); }
  catch (e) { return ""; }
}
function writeVoice(name, content) {
  fs.mkdirSync(voicesDir(), { recursive: true });
  fs.writeFileSync(voicePath(name), content, "utf8");
}
function deleteVoice(name) {
  try { fs.unlinkSync(voicePath(name)); } catch (e) {}
}

function findSpark(name, canonVault) {
  if (!canonVault) return null;
  const low = String(name).trim().toLowerCase() + ".md";
  const walk = (dir) => {
    let entries;
    try { entries = fs.readdirSync(dir); } catch (e) { return null; }
    for (const entry of entries) {
      const full = path.join(dir, entry);
      let st;
      try { st = fs.statSync(full); } catch (e) { continue; }
      if (st.isDirectory()) {
        if (entry === ".obsidian") continue;
        const found = walk(full);
        if (found) return found;
      } else if (entry.toLowerCase() === low) {
        return full;
      }
    }
    return null;
  };
  for (const dirName of ["sparks", ".sparks"]) {
    const base = path.join(canonVault, dirName);
    if (fs.existsSync(base)) {
      const found = walk(base);
      if (found) return found;
    }
  }
  return null;
}

function buildCommand(state, settings) {
  const target = String(state.target || "").trim();
  const parts = [settings.sparksCmd];
  const v = settings.canonVault ? shq(settings.canonVault) : null;
  const model = settings.modelApi.trim() ? shq(settings.modelApi.trim()) : null;
  const voice = state.voice ? shq(state.voice) : null;

  switch (state.action) {
    case "describe":
      parts.push("describe", shq(target));
      if (state.dry) parts.push("-d");
      if (state.replace) parts.push("--replace");
      if (state.extra.trim()) parts.push("-a", shq(state.extra.trim()));
      for (const n of splitList(state.notes)) parts.push("--note", shq(n));
      if (state.discord && state.discordId.trim())
        parts.push("--discord", shq(state.discordId.trim()));
      if (state.discord && state.days.trim()) parts.push("--days", state.days.trim());
      for (const g of splitList(state.grep)) parts.push("--grep", shq(g));
      if (v) parts.push("--vault", v);
      if (model) parts.push("--model", model);
      if (voice) parts.push("--voice", voice);
      break;

    case "restructure":
      parts.push("restructure", shq(target));
      if (state.dry) parts.push("-d");
      if (v) parts.push("--vault", v);
      if (model) parts.push("--model", model);
      if (voice) parts.push("--voice", voice);
      break;

    case "commit":
      parts.push("commit", shq(target));
      if (state.dry) parts.push("--dry-run");
      if (v) parts.push("--vault", v);
      if (settings.mapData) parts.push("--map-data", shq(settings.mapData));
      break;

    case "promote":
      parts.push("promote", shq(target));
      if (state.dry) parts.push("--dry-run");
      if (v) parts.push("--vault", v);
      break;

    case "capture":
      parts.push("capture", shq(target));
      if (state.dry) parts.push("--dry-run");
      if (v) parts.push("--vault", v);
      break;
  }
  return parts.join(" ");
}

class PromptModal extends Modal {
  constructor(app, title, placeholder, onSubmit) {
    super(app);
    this.promptTitle = title;
    this.promptPlaceholder = placeholder;
    this.onSubmit = onSubmit;
    this.input = null;
  }

  onOpen() {
    const { contentEl } = this;
    contentEl.empty();
    this.titleEl.setText(this.promptTitle);
    this.input = contentEl.createEl("input", {
      type: "text",
      placeholder: this.promptPlaceholder,
      cls: "sparks-prompt-input",
    });
    this.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") this.submit();
    });
    const btnRow = contentEl.createEl("div", { cls: "sparks-prompt-btns" });
    const ok = btnRow.createEl("button", { text: "Add" });
    ok.classList.add("mod-cta");
    ok.addEventListener("click", () => this.submit());
    const cancel = btnRow.createEl("button", { text: "Cancel" });
    cancel.addEventListener("click", () => this.close());
    requestAnimationFrame(() => this.input && this.input.focus());
  }

  submit() {
    const v = String((this.input && this.input.value) || "").trim();
    this.close();
    if (v && this.onSubmit) this.onSubmit(v);
  }

  onClose() {
    this.contentEl.empty();
  }
}

class VoiceManagerModal extends Modal {
  constructor(app, plugin, onChanged) {
    super(app);
    this.plugin = plugin;
    this.onChanged = onChanged;
    this.selected = null;
    this.voices = [];
    this.textarea = null;
  }

  onOpen() {
    const { contentEl } = this;
    contentEl.empty();
    this.modalEl.addClass("sparks-voice-modal");
    this.titleEl.setText("Manage voice profiles");

    this.root = contentEl.createEl("div", { cls: "sparks-voice-cols" });
    this.listCol = this.root.createEl("div", { cls: "sparks-voice-list" });
    this.editCol = this.root.createEl("div", { cls: "sparks-voice-edit" });

    this.renderList();
    this.renderEditor();
  }

  renderList() {
    this.listCol.empty();
    this.voices = listVoices();
    if (!this.selected || !this.voices.includes(this.selected)) {
      this.selected = this.voices[0] || null;
    }

    for (const name of this.voices) {
      const row = this.listCol.createEl("div", {
        cls: "sparks-voice-item" + (name === this.selected ? " is-active" : ""),
        text: name,
      });
      row.addEventListener("click", () => {
        this.selected = name;
        this.renderList();
        this.renderEditor();
      });
    }

    const addRow = this.listCol.createEl("div", { cls: "sparks-voice-add" });
    const addBtn = addRow.createEl("button", { text: "Add voice" });
    addBtn.classList.add("mod-cta");
    addBtn.addEventListener("click", () => {
      new PromptModal(this.app, "New voice profile", "voice name",
        (name) => this.createVoice(name)).open();
    });
  }

  createVoice(name) {
    name = String(name || "").trim().replace(/\.md$/i, "");
    if (!name) return;
    if (!/^[a-z0-9_-]+$/i.test(name)) {
      new Notice("Voice names: letters, numbers, - and _ only");
      return;
    }
    if (this.voices.includes(name)) {
      new Notice("A voice named '" + name + "' already exists");
      return;
    }
    writeVoice(name,
      "Write like " + name + ". (Replace this with a description of how the " +
      "model should write.)");
    this.selected = name;
    this.renderList();
    this.renderEditor();
    this.emit();
    new Notice("Added voice '" + name + "'");
  }

  renderEditor() {
    this.editCol.empty();
    if (!this.selected) {
      this.editCol.createEl("p", {
        cls: "sparks-voice-hint",
        text: "Select a voice on the left, or add a new one.",
      });
      return;
    }
    this.editCol.createEl("h3", { text: this.selected });
    if (this.selected === "historian") {
      this.editCol.createEl("p", {
        cls: "sparks-voice-note",
        text: "This is the default voice, used whenever no specific voice is chosen.",
      });
    }
    this.textarea = this.editCol.createEl("textarea", { cls: "sparks-voice-textarea" });
    this.textarea.value = readVoice(this.selected);

    const btnRow = this.editCol.createEl("div", { cls: "sparks-voice-btns" });
    const saveBtn = btnRow.createEl("button", { text: "Save" });
    saveBtn.classList.add("mod-cta");
    saveBtn.addEventListener("click", () => this.save());
    if (this.selected !== "historian") {
      const delBtn = btnRow.createEl("button", { text: "Delete" });
      delBtn.addEventListener("click", () => this.del());
    }
  }

  save() {
    if (!this.selected) return;
    writeVoice(this.selected, this.textarea.value);
    this.emit();
    new Notice("Saved voice '" + this.selected + "'");
  }

  del() {
    if (!this.selected) return;
    deleteVoice(this.selected);
    this.selected = null;
    this.renderList();
    this.renderEditor();
    this.emit();
    new Notice("Deleted voice");
  }

  emit() {
    if (this.onChanged) this.onChanged();
  }

  onClose() {
    this.contentEl.empty();
  }
}

class SparksPane extends ItemView {
  constructor(leaf, plugin) {
    super(leaf);
    this.plugin = plugin;
    this.targetText = null;
    this.targetDirty = false;
    this.describeOnly = [];
    this.discordOnly = [];
    this.voiceOnly = [];
    this.voiceDropdown = null;
  }

  getViewType() {
    return VIEW_TYPE;
  }
  getDisplayText() {
    return "Sparks";
  }
  getIcon() {
    return "sparkles";
  }

  async onOpen() {
    this.buildUI();
    this.registerEvent(
      this.app.workspace.on("active-leaf-change", () => this.refreshTarget())
    );
  }

  buildUI() {
    const { contentEl } = this;
    contentEl.empty();
    contentEl.addClass("sparks-pane");

    const ctl = contentEl.createDiv({ cls: "sparks-controls" });
    const prev = contentEl.createDiv({ cls: "sparks-preview" });
    prev.style.display = "none";
    this.controlsEl = ctl;
    this.previewWrapper = prev;

    const s = this.plugin.settings;
    this.state = {
      action: "describe",
      target: "",
      replace: false,
      dry: false,
      extra: "",
      notes: "",
      discord: false,
      discordId: s.discordUserId,
      days: s.days,
      grep: s.grep,
      voice: "",
    };

    const intoGroup = (group, setting) => {
      if (group) group.push(setting.settingEl);
      return setting;
    };
    const sec = (group, text) => {
      const el = ctl.createEl("div", { cls: "sparks-section", text });
      if (group) group.push(el);
      return el;
    };

    // Action (always)
    new Setting(ctl)
      .setName("Action")
      .addDropdown((d) => {
        d.addOption("describe", "Describe");
        d.addOption("restructure", "Restructure");
        d.addOption("commit", "Commit to map");
        d.addOption("promote", "Promote to vault");
        d.addOption("capture", "Capture note");
        d.setValue("describe").onChange((v) => {
          this.state.action = v;
          this.refreshVisibility();
        });
      });

    new Setting(ctl).addButton((btn) =>
      btn.setIcon("search")
        .setButtonText("Preview spark")
        .onClick(() => this.previewSpark())
    );

    // Target (always)
    new Setting(ctl)
      .setName("Target spark")
      .setDesc("follows the note you're viewing")
      .addText((t) => {
        this.targetText = t;
        t.onChange((v) => {
          this.targetDirty = true;
          this.state.target = v;
        });
      });

    const voiceSetting = intoGroup(this.voiceOnly, new Setting(ctl)
      .setName("Voice")
      .setDesc("prose style / persona (historian is the default)")
      .addDropdown((d) => {
        this.voiceDropdown = d;
        this.populateVoiceOptions();
        d.setValue(this.state.voice).onChange((v) => (this.state.voice = v));
      }));

    voiceSetting.controlEl.classList.add("sparks-voice-control");
    const gear = voiceSetting.controlEl.createEl("button", {
      cls: "clickable-icon sparks-voice-gear",
      attr: { type: "button", "aria-label": "manage voice profiles" },
    });
    setIcon(gear, "gear");
    gear.addEventListener("click", () =>
      new VoiceManagerModal(
        this.app, this.plugin, () => this.refreshVoiceOptions()
      ).open()
    );

    sec(this.describeOnly, "Describe options");

    intoGroup(this.describeOnly, new Setting(ctl)
      .setName("Replace")
      .setDesc("regenerate fresh instead of adding new sentences")
      .addToggle((t) => t.setValue(false).onChange((v) => (this.state.replace = v))));

    intoGroup(this.describeOnly, new Setting(ctl)
      .setName("Extra direction (-a)")
      .addTextArea((t) =>
        t.setPlaceholder("e.g. emphasise the tragedy of her legacy")
          .onChange((v) => (this.state.extra = v))));

    intoGroup(this.describeOnly, new Setting(ctl)
      .setName("Canon notes (--note)")
      .setDesc("comma-separated titles to reference")
      .addText((t) =>
        t.setPlaceholder("Vaeloran Coalition, Old Modellia")
          .onChange((v) => (this.state.notes = v))));

    intoGroup(this.describeOnly, new Setting(ctl)
      .setName("Use Discord")
      .setDesc("scrape a DM as source material")
      .addToggle((t) =>
        t.setValue(false).onChange((v) => {
          this.state.discord = v;
          this.refreshVisibility();
        })));

    intoGroup(this.discordOnly, new Setting(ctl)
      .setName("Discord user id")
      .addText((t) =>
        t.setValue(s.discordUserId).onChange((v) => {
          this.state.discordId = v;
          s.discordUserId = v;
          this.plugin.saveSettings();
        })));

    intoGroup(this.discordOnly, new Setting(ctl)
      .setName("Days back")
      .addText((t) => t.setValue(s.days).onChange((v) => (this.state.days = v))));

    intoGroup(this.describeOnly, new Setting(ctl)
      .setName("Grep")
      .setDesc("comma-separated terms")
      .addText((t) => t.setValue(s.grep).onChange((v) => (this.state.grep = v))));

    sec(null, "Other");
    new Setting(ctl)
      .setName("Dry run")
      .setDesc("preview the command without writing")
      .addToggle((t) => t.setValue(false).onChange((v) => (this.state.dry = v)));

    new Setting(ctl).addButton((btn) =>
      btn.setButtonText("Run").setCta().onClick(() => this.run())
    );

    this.output = ctl.createEl("pre", { cls: "sparks-output" });
    this.output.setText("(output will appear here)");

    this.refreshTarget();
    this.refreshVisibility();
  }

  refreshVisibility() {
    const isDescribe = this.state.action === "describe";
    const isRestructure = this.state.action === "restructure";
    for (const el of this.describeOnly) {
      el.style.display = isDescribe ? "" : "none";
    }
    const showVoice = isDescribe || isRestructure;
    for (const el of this.voiceOnly) {
      el.style.display = showVoice ? "" : "none";
    }
    const showDiscord = isDescribe && this.state.discord;
    for (const el of this.discordOnly) {
      el.style.display = showDiscord ? "" : "none";
    }
  }

  populateVoiceOptions() {
    const d = this.voiceDropdown;
    if (!d) return;
    d.selectEl.empty();
    d.addOption("", "Historian (default)");
    for (const v of listVoices()) {
      if (v !== "historian") d.addOption(v, v);
    }
  }

  refreshVoiceOptions() {
    if (!this.voiceDropdown) return;
    const current = this.state.voice;
    this.populateVoiceOptions();
    const names = listVoices();
    if (current && names.includes(current)) {
      this.voiceDropdown.setValue(current);
    } else {
      this.state.voice = "";
      this.voiceDropdown.setValue("");
    }
  }

  refreshTarget() {
    const active = this.app.workspace.getActiveFile();
    const name = active ? active.basename : "";
    if (!name) return;
    if (this.targetDirty) return; // respect a hand-typed target
    this.state.target = name;
    if (this.targetText) this.targetText.setValue(name);
  }

  run() {
    const target = String(this.state.target || "").trim();
    if (!target) {
      new Notice("No target spark set");
      return;
    }
    const cmd = buildCommand(this.state, this.plugin.settings);
    this.output.setText("$ " + cmd + "\n\nrunning…");
    exec(cmd, { maxBuffer: 10 * 1024 * 1024 }, (err, stdout, stderr) => {
      const out = (stdout || "") + (stderr || "");
      const code = err && typeof err.code === "number" ? err.code : err ? 1 : 0;
      this.output.setText("$ " + cmd + "\n" + (code ? "(exit " + code + ")\n\n" : "") + out);
    });
  }

  previewSpark() {
    const target = String(this.state.target || "").trim();
    if (!target) {
      new Notice("No target spark set");
      return;
    }
    const canonVault = this.plugin.settings.canonVault;
    const p = findSpark(target, canonVault);
    const el = this.previewWrapper;
    el.empty();

    const bar = el.createDiv({ cls: "sparks-preview-bar" });
    const back = bar.createEl("button", { cls: "sparks-preview-back", text: "← Back" });
    back.addEventListener("click", () => this.exitPreview());
    bar.createEl("span", { cls: "sparks-preview-title", text: target });

    const body = el.createDiv({ cls: "sparks-preview-body markdown-preview-view" });
    if (!p) {
      const where = canonVault ? path.join(canonVault, "sparks") : "(canon vault unset)";
      body.createEl("p", { cls: "sparks-preview-empty", text: "no spark found: " + target + " (looked under " + where + ")" });
    } else {
      try {
        let md = fs.readFileSync(p, "utf8");
        if (md.startsWith("---")) {
          const idx = md.indexOf("\n---", 3);
          if (idx !== -1) md = md.slice(idx + 4);
        }
        MarkdownRenderer.render(this.app, md, body, p, this);
      } catch (e) {
        body.createEl("p", { cls: "sparks-preview-empty", text: "error reading " + p + ": " + e.message });
      }
    }

    this.setPreviewMode(true);
  }

  exitPreview() {
    this.setPreviewMode(false);
  }

  setPreviewMode(on) {
    if (this.previewWrapper) this.previewWrapper.style.display = on ? "" : "none";
    if (this.controlsEl) this.controlsEl.style.display = on ? "none" : "";
  }
}

class SparksSettingTab extends PluginSettingTab {
  constructor(app, plugin) {
    super(app, plugin);
    this.plugin = plugin;
  }

  display() {
    const { containerEl } = this;
    containerEl.empty();
    const s = this.plugin.settings;
    const save = async () => await this.plugin.saveSettings();

    containerEl.createEl("h2", { text: "Sparks" });

    new Setting(containerEl)
      .setName("sparks command")
      .setDesc("absolute path to the sparks CLI")
      .addText((t) =>
        t.setValue(s.sparksCmd).onChange(async (v) => { s.sparksCmd = v.trim(); await save(); })
      );

    new Setting(containerEl)
      .setName("Canon vault")
      .setDesc("where sparks/ and canon articles live (the PARENT vault if this is the sparks vault)")
      .addText((t) =>
        t.setValue(s.canonVault).onChange(async (v) => { s.canonVault = v.trim(); await save(); })
      );

    new Setting(containerEl)
      .setName("Map files")
      .setDesc("directory holding the era map-save folders")
      .addText((t) =>
        t.setValue(s.mapData).onChange(async (v) => { s.mapData = v.trim(); await save(); })
      );

    new Setting(containerEl)
      .setName("Default days back")
      .addText((t) =>
        t.setValue(s.days).onChange(async (v) => { s.days = v.trim(); await save(); })
      );

    new Setting(containerEl)
      .setName("Default grep")
      .setDesc("comma-separated terms")
      .addText((t) =>
        t.setValue(s.grep).onChange(async (v) => { s.grep = v.trim(); await save(); })
      );

    new Setting(containerEl)
      .setName("Model")
      .setDesc("model id passed via --model (blank = whatever the profile / backend defaults to)")
      .addText((t) =>
        t.setValue(s.modelApi).onChange(async (v) => { s.modelApi = v.trim(); await save(); })
      );
  }
}

module.exports = class SparksPlugin extends Plugin {
  async onload() {
    await this.loadSettings();
    if (!this.settings.canonVault) {
      let bp = vaultPath(this.app);
      // If this vault IS the sparks staging folder (opened as its own vault),
      // the canon vault is its PARENT: sparks live at <parent>/sparks/, not
      // <sparks>/sparks/.
      const base = path.basename(bp);
      if ((base === "sparks" || base === ".sparks") &&
          !fs.existsSync(path.join(bp, "sparks")) &&
          !fs.existsSync(path.join(bp, ".sparks"))) {
        bp = path.dirname(bp);
      }
      this.settings.canonVault = bp;
      if (!this.settings.mapData) this.settings.mapData = path.join(bp, "map data");
      await this.saveSettings();
    }

    this.registerView(VIEW_TYPE, (leaf) => new SparksPane(leaf, this));

    this.addRibbonIcon("sparkles", "Open Sparks pane", () => this.togglePane());
    this.addCommand({
      id: "open-sparks-pane",
      name: "Open Sparks pane",
      callback: () => this.togglePane(),
    });
    this.addSettingTab(new SparksSettingTab(this.app, this));
  }

  async loadSettings() {
    this.settings = Object.assign({}, DEFAULT_SETTINGS, await this.loadData());
  }
  async saveSettings() {
    await this.saveData(this.settings);
  }

  async togglePane() {
    const leaves = this.app.workspace.getLeavesOfType(VIEW_TYPE);
    if (leaves.length) {
      this.app.workspace.revealLeaf(leaves[0]);
    } else {
      await this.app.workspace.getRightLeaf(false).setViewState({
        type: VIEW_TYPE,
        active: true,
      });
    }
  }
};
