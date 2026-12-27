// SPDX-License-Identifier: GPL-3.0-or-later
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using Il2CppInterop.Runtime.Attributes;
using TMPro;
using UnityEngine;
using UnityEngine.TextCore.LowLevel;
using Object = UnityEngine.Object;

namespace BelarusianFonts;

[BepInPlugin("by.belloc.ebb.fonts", "Belarusian Fonts", "1.2.2")]
public sealed class Plugin : BasePlugin
{
    internal static ManualLogSource Logger = null!;
    internal static string DirectoryName = null!;

    public override void Load()
    {
        Logger = Log;
        DirectoryName = Path.Combine(Path.GetDirectoryName(typeof(Plugin).Assembly.Location)!, "fonts");
        AddComponent<FontController>();
    }
}

public sealed class FontController : MonoBehaviour
{
    private const string Alphabet = "АБВГДЕЁЖЗІЙКЛМНОПРСТУЎФХЦЧШЫЬЭЮЯабвгдеёжзійклмнопрстуўфхцчшыьэюя";
    private readonly Dictionary<int, Saved> originals = new();
    private readonly Dictionary<int, TextMeshProUGUI> pending = new();
    private readonly Dictionary<string, TMP_FontAsset> faces = new();
    private Il2CppSystem.Action<Object> callback;
    private readonly Dictionary<long, Material> materials = new();
    private bool active;
    private bool failed;
    private string lastLanguage;
    private float scanAt;
    private int reports;
    private readonly HashSet<string> reported = new();

    private sealed class Saved
    {
        public readonly TextMeshProUGUI Label;
        public readonly TMP_FontAsset Font;
        public readonly Material Material;
        public readonly float Size, Min, Max;
        public readonly bool Auto;
        public readonly TextWrappingModes Wrap;
        public readonly HorizontalAlignmentOptions Align;
        public readonly Vector4 Margin;
        public bool Fitted, Runes;

        public Saved(TextMeshProUGUI label, TMP_FontAsset font, Material material)
        {
            Label = label;
            Font = font;
            Material = material;
            Size = label.fontSize;
            Min = label.fontSizeMin;
            Max = label.fontSizeMax;
            Auto = label.enableAutoSizing;
            Wrap = label.textWrappingMode;
            Align = label.horizontalAlignment;
            Margin = label.margin;
        }
    }

    public FontController(IntPtr ptr) : base(ptr) { }

    [HideFromIl2Cpp]
    private static TMP_FontAsset LoadFace(string name, bool upright = false)
    {
        string path = Path.Combine(Plugin.DirectoryName, name + ".ttf");
        if (!File.Exists(path)) throw new FileNotFoundException(name);
        var face = TMP_FontAsset.CreateFontAsset(path, 0, 64, 7, GlyphRenderMode.SDFAA,
            1024, 1024, AtlasPopulationMode.Dynamic, true);
        if (!face) throw new InvalidOperationException(name);
        face.name = "BE " + name + (upright ? " Sheet" : "");
        // У гатовага курсіву ўжо ёсць нахіл. Не дадаём другі праз TextMeshPro.
        if (upright || name.EndsWith("Italic", StringComparison.Ordinal)) face.italicStyle = 0;
        face.hideFlags = HideFlags.HideAndDontSave;
        face.material.name = face.name + " Material";
        face.material.hideFlags = HideFlags.HideAndDontSave;
        face.atlasTexture.hideFlags = HideFlags.HideAndDontSave;
        if (!face.TryAddCharacters(Alphabet + " 0123456789.,:!?-()", out string missing))
            throw new InvalidOperationException($"{name} — бракуе літар {missing}");
        face.TryAddCharacters("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz«»„“”’…–— ·/−+%[]");
        return face;
    }

    [HideFromIl2Cpp]
    private void Prepare()
    {
        if (faces.Count != 0) return;
        foreach (string family in new[] { "Jost", "Literata" })
        {
            foreach (string style in new[] { "Regular", "Bold", "Italic", "BoldItalic" })
            {
                string key = family + "-" + style;
                faces.Add(key, LoadFace(key));
            }
            Plugin.Logger.LogInfo($"{family} — чатыры напісанні, усе беларускія літары ёсць.");
        }
        callback = (Action<Object>)OnTextChanged;
        TMPro_EventManager.TEXT_CHANGED_EVENT.Add(callback);
    }

    [HideFromIl2Cpp]
    private void OnTextChanged(Object obj)
    {
        if (!active || failed || !obj) return;
        var text = obj.TryCast<TextMeshProUGUI>();
        if (text) pending[text.GetInstanceID()] = text;
    }

    [HideFromIl2Cpp]
    private static bool IsDialogue(TextMeshProUGUI label)
    {
        var dm = DialogManager.instance;
        if (!dm) return false;
        if (label == dm.TextBox || label == dm.ChoiceBox || label == dm.EventBox) return true;
        if (dm.ContinuePart && label.transform.IsChildOf(dm.ContinuePart.transform)) return false;
        var scroll = dm.scrollRect;
        if (scroll && scroll.content && label.transform.IsChildOf(scroll.content)) return true;
        var choices = dm.CurrentChoicePartHolder;
        return choices && label.transform.IsChildOf(choices.transform);
    }

    // У падказках характарыстык гульня нахіляе ўвесь абзац.
    // Асобны варыянт Jost пакідае прамы тэкст і не закранае вылучэнні ў рэпліках.
    [HideFromIl2Cpp]
    private TMP_FontAsset SheetDescription()
    {
        const string key = "Jost-Sheet";
        if (!faces.TryGetValue(key, out var face))
        {
            face = LoadFace("Jost-Regular", upright: true);
            faces.Add(key, face);
            Plugin.Logger.LogInfo("Падказкі характарыстык — Jost Regular без нахілу.");
        }
        return face;
    }

    [HideFromIl2Cpp]
    private static bool Cyrillic(string value)
    {
        if (value != null)
            foreach (char ch in value)
                if (ch >= '\u0400' && ch <= '\u04ff') return true;
        return false;
    }

    [HideFromIl2Cpp]
    private static void Restore(Saved s)
    {
        if (!s.Label) return;
        if (!s.Runes && s.Font && s.Label.font && s.Label.font.name.StartsWith("BE ", StringComparison.Ordinal))
        {
            s.Label.font = s.Font;
            if (s.Material) s.Label.fontSharedMaterial = s.Material;
        }
        if (!s.Fitted) return;
        s.Label.enableAutoSizing = s.Auto;
        s.Label.fontSizeMin = s.Min;
        s.Label.fontSizeMax = s.Max;
        s.Label.fontSize = s.Size;
        s.Label.horizontalAlignment = s.Align;
        s.Label.textWrappingMode = s.Wrap;
        s.Label.margin = s.Margin;
    }

    [HideFromIl2Cpp]
    private void ResetLabels()
    {
        active = false;
        pending.Clear();
        foreach (var s in originals.Values) Restore(s);
        originals.Clear();
    }

    [HideFromIl2Cpp]
    private void Apply(TextMeshProUGUI label)
    {
        if (!label || !label.isActiveAndEnabled || !label.font) return;
        int id = label.GetInstanceID();
        originals.TryGetValue(id, out var saved);
        if (!Cyrillic(label.text))
        {
            if (saved?.Runes == true && saved.Label && saved.Font == label.font) return;
            if (saved != null) { Restore(saved); originals.Remove(id); }
            FitRunes(label, id);
            return;
        }
        if (saved?.Runes == true)
        {
            Restore(saved);
            originals.Remove(id);
            saved = null;
        }
        var current = label.font;
        if (saved == null || !saved.Label || !saved.Font || !current.name.StartsWith("BE ", StringComparison.Ordinal))
        {
            saved = new Saved(label, current, label.fontSharedMaterial);
            originals[id] = saved;
        }
        string name = saved.Font.name;
        if (name.Contains("Runic", StringComparison.OrdinalIgnoreCase)) return;
        string family = IsDialogue(label) ? "Literata" : "Jost";
        bool bold = (label.fontStyle & FontStyles.Bold) != 0 || name.Contains("Bold", StringComparison.OrdinalIgnoreCase);
        bool italic = (label.fontStyle & FontStyles.Italic) != 0 || name.Contains("Italic", StringComparison.OrdinalIgnoreCase);
        string style = bold ? (italic ? "BoldItalic" : "Bold") : (italic ? "Italic" : "Regular");
        var canvas = CanvasManager.instance;
        var hover = canvas ? canvas.SheetHover : null;
        var target = hover && hover.Desc == label ? SheetDescription() : faces[family + "-" + style];
        if (current != target)
        {
            label.font = target;
            label.fontSharedMaterial = ForLabel(saved.Material, target);
            label.RecalculateMasking();
            label.RecalculateClipping();
            if (family == "Jost" && !saved.Fitted) Fit(saved);
            label.UpdateMeshPadding();
            label.SetAllDirty();
            if (reports++ < 300) Plugin.Logger.LogDebug($"{label.transform.parent?.name}/{label.name} — {name} → {target.name}, {label.rectTransform.rect.width}×{label.rectTransform.rect.height}, {label.fontSize}, {label.fontStyle}, {label.text.Length}, {saved.Fitted}");
        }
        else if (!reported.Contains(family) && label.textInfo != null)
        {
            var info = label.textInfo;
            for (int i = 0; i < info.characterCount; i++)
            {
                var ch = info.characterInfo[i];
                if (ch.character < 0x400 || ch.character > 0x4ff || !ch.fontAsset) continue;
                if (!ch.fontAsset.name.StartsWith("BE ", StringComparison.Ordinal)) continue;
                Plugin.Logger.LogInfo($"Гліфы ў TextMeshPro — {ch.fontAsset.name}.");
                reported.Add(family);
                break;
            }
        }
    }

    // Схаваныя звесткі застаюцца рунамі. Падганяем толькі вузкае поле светапогляду.
    [HideFromIl2Cpp]
    private void FitRunes(TextMeshProUGUI t, int id)
    {
        var rect = t.rectTransform.rect;
        if (rect.width < 90 || rect.width > 155 || rect.height < 45 || rect.height > 85) return;
        var canvas = CanvasManager.instance;
        if (!canvas || !canvas.BeholdSheetUI || !t.transform.IsChildOf(canvas.BeholdSheetUI.transform)) return;
        var piece = t.GetComponentInParent<BeholdPiece>();
        if (!piece || piece.Unlocked || piece.mainText != t) return;
        var s = new Saved(t, t.font, t.fontSharedMaterial) { Runes = true, Fitted = true };
        originals[id] = s;
        t.fontSizeMax = s.Size * 0.70f;
        t.fontSizeMin = s.Size * 0.45f;
        t.enableAutoSizing = true;
    }

    [HideFromIl2Cpp]
    private static void Fit(Saved s)
    {
        var t = s.Label;
        var rect = t.rectTransform.rect;
        if (rect.width <= 0 || rect.height <= 0) return;
        var canvas = CanvasManager.instance;
        var sheet = canvas && canvas.BeholdSheetUI && t.transform.IsChildOf(canvas.BeholdSheetUI.transform);
        // Кнопка ініцыялізуецца яшчэ да таго, як з’яўляецца CanvasManager.
        bool roll = t.name == "MainTXT" && t.transform.parent?.name == "DiceButton"
            && t.text.Contains("Зірнуць", StringComparison.OrdinalIgnoreCase);
        bool header = t.name == "Title" && rect.height <= 65 && rect.width >= 380;
        bool field = sheet && rect.height <= 54 && rect.width >= 155 && t.text.Length < 55;
        if (!header && !field && !roll) return;
        if (t.text.Contains('\n')) return;
        s.Fitted = true;
        t.fontSizeMax = s.Size;
        t.fontSizeMin = s.Size * 0.6f;
        t.enableAutoSizing = true;
        t.textWrappingMode = TextWrappingModes.NoWrap;
        if (field) t.horizontalAlignment = HorizontalAlignmentOptions.Left;
        if (roll)
        {
            t.horizontalAlignment = HorizontalAlignmentOptions.Right;
            var margin = s.Margin;
            margin.x = Math.Max(margin.x, rect.width * 0.28f);
            t.margin = margin;
        }
    }

    // У гульнявога матэрыялу ёсць варыянт шэйдара для абрэзкі тэксту маскай.
    // Захоўваем яго і бяром ад новага шрыфту толькі атлас і яго метрыкі.
    [HideFromIl2Cpp]
    private Material ForLabel(Material source, TMP_FontAsset face)
    {
        if (!source || !source.HasProperty("_GradientScale")) return face.material;
        long key = ((long)source.GetInstanceID() << 32) | (uint)face.GetInstanceID();
        if (materials.TryGetValue(key, out var cached) && cached) return cached;
        var copy = new Material(source);
        copy.hideFlags = HideFlags.HideAndDontSave;
        copy.name = face.name + " " + source.name;
        copy.mainTexture = face.atlasTexture;
        foreach (var prop in new[] { "_TextureWidth", "_TextureHeight", "_GradientScale", "_WeightNormal", "_WeightBold" })
            if (copy.HasProperty(prop) && face.material.HasProperty(prop))
                copy.SetFloat(prop, face.material.GetFloat(prop));
        materials[key] = copy;
        if (materials.Count < 8) Plugin.Logger.LogInfo($"Матэрыял {copy.name}, шэйдар {copy.shader.name}");
        return copy;
    }

    public void LateUpdate()
    {
        if (failed) return;
        try
        {
            var data = LocalizationManager.CurrentLocalizationData;
            string language = data?.Language ?? "";
            if (lastLanguage != language)
            {
                lastLanguage = language;
                Plugin.Logger.LogInfo($"Мова гульні — {language}");
                ResetLabels();
                if (language.Equals("Belarusian", StringComparison.OrdinalIgnoreCase) ||
                    language.Equals("BE", StringComparison.OrdinalIgnoreCase) || language == "Беларуская")
                {
                    Prepare();
                    active = true;
                    scanAt = 0;
                }
            }
            if (!active) return;
            if (Time.unscaledTime >= scanAt)
            {
                scanAt = Time.unscaledTime + 2f;
                foreach (var id in originals.Where(kv => !kv.Value.Label).Select(kv => kv.Key).ToArray())
                    originals.Remove(id);
                foreach (var label in Object.FindObjectsOfType<TextMeshProUGUI>())
                    if (label) pending[label.GetInstanceID()] = label;
            }
            if (pending.Count == 0) return;
            var work = pending.Values.ToArray();
            pending.Clear();
            foreach (var label in work) Apply(label);
        }
        catch (Exception ex)
        {
            failed = true;
            Plugin.Logger.LogError(ex);
            ResetLabels();
        }
    }

    public void OnDestroy()
    {
        if (callback != null) TMPro_EventManager.TEXT_CHANGED_EVENT.Remove(callback);
    }
}
