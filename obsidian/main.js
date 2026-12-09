const {
  Plugin,
  ItemView,
  Notice,
  Setting,
  PluginSettingTab,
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

function buildCommand(state, settings) {
  const target = String(state.target || "").trim();
  const parts = [settings.sparksCmd];
  const v = settings.canonVault ? shq(settings.canonVault) : null;
  const model = settings.modelApi.trim() ? shq(settings.modelApi.trim()) : null;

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
      break;

    case "restructure":
      parts.push("restructure", shq(target));
      if (state.dry) parts.push("-d");
      if (v) parts.push("--vault", v);
      if (model) parts.push("--model", model);
      break;

    case "commit":
      parts.push("commit", shq(target));
      if (state.dry) parts.push("--dry-run");
      if (v) parts.push("--vault", v);
      if (settings.mapData) parts.push("--map-data", shq(settings.mapData));
      break;
  }
  return parts.join(" ");
}

class SparksPane extends ItemView {
  constructor(leaf, plugin) {
    super(leaf);
    this.plugin = plugin;
    this.targetText = null;
    this.targetDirty = false;
    this.describeOnly = [];
    this.discordOnly = [];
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
    };

    const intoGroup = (group, setting) => {
      if (group) group.push(setting.settingEl);
      return setting;
    };
    const sec = (group, text) => {
      const el = contentEl.createEl("div", { cls: "sparks-section", text });
      if (group) group.push(el);
      return el;
    };

    // Action (always)
    new Setting(contentEl)
      .setName("Action")
      .addDropdown((d) => {
        d.addOption("describe", "Describe");
        d.addOption("restructure", "Restructure");
        d.addOption("commit", "Commit to map");
        d.setValue("describe").onChange((v) => {
          this.state.action = v;
          this.refreshVisibility();
        });
      });

    // Target (always)
    new Setting(contentEl)
      .setName("Target spark")
      .setDesc("follows the note you're viewing")
      .addText((t) => {
        this.targetText = t;
        t.onChange((v) => {
          this.targetDirty = true;
          this.state.target = v;
        });
      });

    sec(this.describeOnly, "Describe options");

    intoGroup(this.describeOnly, new Setting(contentEl)
      .setName("Replace")
      .setDesc("regenerate fresh instead of adding new sentences")
      .addToggle((t) => t.setValue(false).onChange((v) => (this.state.replace = v))));

    intoGroup(this.describeOnly, new Setting(contentEl)
      .setName("Extra direction (-a)")
      .addTextArea((t) =>
        t.setPlaceholder("e.g. emphasise the tragedy of her legacy")
          .onChange((v) => (this.state.extra = v))));

    intoGroup(this.describeOnly, new Setting(contentEl)
      .setName("Canon notes (--note)")
      .setDesc("comma-separated titles to reference")
      .addText((t) =>
        t.setPlaceholder("Vaeloran Coalition, Old Modellia")
          .onChange((v) => (this.state.notes = v))));

    intoGroup(this.describeOnly, new Setting(contentEl)
      .setName("Use Discord")
      .setDesc("scrape a DM as source material")
      .addToggle((t) =>
        t.setValue(false).onChange((v) => {
          this.state.discord = v;
          this.refreshVisibility();
        })));

    intoGroup(this.discordOnly, new Setting(contentEl)
      .setName("Discord user id")
      .addText((t) =>
        t.setValue(s.discordUserId).onChange((v) => {
          this.state.discordId = v;
          s.discordUserId = v;
          this.plugin.saveSettings();
        })));

    intoGroup(this.discordOnly, new Setting(contentEl)
      .setName("Days back")
      .addText((t) => t.setValue(s.days).onChange((v) => (this.state.days = v))));

    intoGroup(this.describeOnly, new Setting(contentEl)
      .setName("Grep")
      .setDesc("comma-separated terms")
      .addText((t) => t.setValue(s.grep).onChange((v) => (this.state.grep = v))));

    sec(null, "Other");
    new Setting(contentEl)
      .setName("Dry run")
      .setDesc("preview the command without writing")
      .addToggle((t) => t.setValue(false).onChange((v) => (this.state.dry = v)));

    new Setting(contentEl).addButton((btn) =>
      btn.setButtonText("Run").setCta().onClick(() => this.run())
    );

    this.output = contentEl.createEl("pre", { cls: "sparks-output" });
    this.output.setText("(output will appear here)");

    this.refreshTarget();
    this.refreshVisibility();
  }

  refreshVisibility() {
    const isDescribe = this.state.action === "describe";
    for (const el of this.describeOnly) {
      el.style.display = isDescribe ? "" : "none";
    }
    const showDiscord = isDescribe && this.state.discord;
    for (const el of this.discordOnly) {
      el.style.display = showDiscord ? "" : "none";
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
      .setDesc("where .sparks/ and canon articles live (the PARENT vault if this is the .sparks vault)")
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
      .setName("Model / API")
      .setDesc("override the loregen model id (blank = the loregen profile's own)")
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
      // If this vault IS the .sparks staging folder (opened as its own vault),
      // the canon vault is its PARENT: sparks live at <parent>/.sparks/, not
      // <.sparks>/.sparks/.
      if (!fs.existsSync(path.join(bp, ".sparks")) && path.basename(bp) === ".sparks") {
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
