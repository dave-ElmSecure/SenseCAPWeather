using System.Globalization;
using System.Resources;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;

namespace SenseCAP_Weather.Support;

/// <summary>
/// The app's translations: French, German, Spanish, Italian, Dutch, and
/// Brazilian and European Portuguese, picked automatically from Windows'
/// display language (<see cref="CultureInfo.CurrentUICulture"/>) with
/// English as the fallback. The Windows counterpart of the Apple apps'
/// Localizable.xcstrings.
/// </summary>
/// <remarks>
/// <para>
/// Keys are the English text itself (with .NET composite-format
/// placeholders such as <c>{0}</c> where a value goes in), so code reads
/// naturally and an untranslated key simply shows in English. The
/// translations live in <c>Resources/Strings.&lt;culture&gt;.resx</c>, which
/// the .NET SDK compiles into satellite assemblies; <c>Strings.resx</c> holds
/// the English originals. <c>Strings.pt.resx</c> is a copy of pt-PT, so every
/// Portuguese culture other than pt-BR falls back to European Portuguese
/// rather than English.
/// </para>
/// <para>
/// XAML stays plain English: each window or control calls
/// <see cref="TranslateTree"/> right after <c>InitializeComponent()</c>,
/// which swaps its static text for the translation. Text set later from
/// code goes through <see cref="T"/> or <see cref="F"/> instead.
/// </para>
/// </remarks>
public static class Loc
{
    /// <summary>
    /// The compiled string tables, looked up case-sensitively first.
    /// </summary>
    private static readonly ResourceManager Strings =
        new("SenseCAP_Weather.Resources.Strings", typeof(Loc).Assembly);

    /// <summary>
    /// The same tables, looked up ignoring case: <see cref="T"/>'s fallback
    /// for keys stored in another case. A .resx can't hold two keys that
    /// differ only in case: the compiler keeps the first and drops the
    /// other with warning MSB3568. So each such pair is stored once:
    /// "24 Hours" serves "24 hours" too, and the mixed-case "Temperature" and
    /// "Wind Speed" serve XAML's all-caps section headers ("TEMPERATURE",
    /// "WIND SPEED"), whose translations <see cref="T"/> capitalizes.
    /// </summary>
    private static readonly ResourceManager StringsIgnoringCase =
        new("SenseCAP_Weather.Resources.Strings", typeof(Loc).Assembly) { IgnoreCase = true };

    /// <summary>
    /// Translates <paramref name="english"/> into the current UI language.
    /// </summary>
    /// <param name="english">The English text, exactly as it appears as a key in Strings.resx.</param>
    /// <returns>The translation, or <paramref name="english"/> itself when there is none (English UI, or a key that isn't in the tables).</returns>
    /// <remarks>
    /// A key with no exact match is looked up again ignoring case (see
    /// <see cref="StringsIgnoringCase"/>). If that only finds the English
    /// original in another case (an English UI, or a language with no
    /// translations), <paramref name="english"/> is returned as written.
    /// For an all-caps <paramref name="english"/> (a section header), the
    /// translation is capitalized in the UI language, e.g. "TEMPERATURE"
    /// becomes "TEMPÉRATURE" in French, from the key "Temperature".
    /// </remarks>
    public static string T(string english)
    {
        var culture = CultureInfo.CurrentUICulture;
        try
        {
            if (Strings.GetString(english, culture) is { } exact)
                return exact;
            var other = StringsIgnoringCase.GetString(english, culture);
            if (other is null || string.Equals(other, english, StringComparison.OrdinalIgnoreCase))
                return english;
            return IsAllCaps(english) ? other.ToUpper(culture) : other;
        }
        catch (MissingManifestResourceException)
        {
            return english;
        }
    }

    /// <summary>
    /// Whether <paramref name="text"/> has letters and all of them are
    /// capitals, like the settings section header "WIND SPEED".
    /// </summary>
    /// <param name="text">The text to check.</param>
    /// <returns>True for all-caps text; false if any letter is lower case, or there are no letters.</returns>
    private static bool IsAllCaps(string text) =>
        text.Any(char.IsLetter) && !text.Any(char.IsLower);

    /// <summary>
    /// Translates a composite format string and fills in its placeholders,
    /// formatting the arguments with the current culture.
    /// </summary>
    /// <param name="englishFormat">The English format string, e.g. <c>"Could not reach SenseCAP: {0}"</c>; its translation may reorder the placeholders.</param>
    /// <param name="args">The values for <c>{0}</c>, <c>{1}</c>, ….</param>
    /// <returns>The translated, formatted text.</returns>
    public static string F(string englishFormat, params object?[] args) =>
        string.Format(CultureInfo.CurrentCulture, T(englishFormat), args);

    /// <summary>
    /// Replaces the static English text of <paramref name="root"/> and
    /// everything in its logical tree with translations: <see cref="Window.Title"/>,
    /// <see cref="TextBlock.Text"/>, <see cref="Run.Text"/>, string
    /// <see cref="ContentControl.Content"/> and <see cref="HeaderedContentControl.Header"/>,
    /// and string tooltips. A leading run of non-letters (an emoji or arrow
    /// such as "📊  " or "↓ ") is kept and only the words after it are
    /// translated. Text with no translation is left alone, so calling this
    /// on an English system changes nothing.
    /// </summary>
    /// <param name="root">The window or user control just built by <c>InitializeComponent()</c>.</param>
    public static void TranslateTree(DependencyObject root)
    {
        switch (root)
        {
            case Window window:
                window.Title = Translate(window.Title);
                break;
            case TextBlock textBlock when textBlock.Inlines.Count <= 1:
                textBlock.Text = Translate(textBlock.Text);
                break;
            case Run run:
                run.Text = Translate(run.Text);
                break;
        }
        if (root is HeaderedContentControl { Header: string header } headered)
        {
            headered.Header = Translate(header);
        }
        if (root is ContentControl { Content: string content } contentControl)
        {
            contentControl.Content = Translate(content);
        }
        if (root is FrameworkElement { ToolTip: string toolTip } element)
        {
            element.ToolTip = Translate(toolTip);
        }
        foreach (var child in LogicalTreeHelper.GetChildren(root))
        {
            if (child is DependencyObject dependencyObject)
            {
                TranslateTree(dependencyObject);
            }
        }
    }

    /// <summary>
    /// Translates one piece of XAML text, keeping its non-letter prefix.
    /// </summary>
    /// <param name="text">The text as written in XAML (may be null or empty).</param>
    /// <returns>The translated text, or <paramref name="text"/> unchanged when there is no translation.</returns>
    private static string Translate(string? text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return text ?? "";
        }
        var start = 0;
        while (start < text.Length && !char.IsLetter(text[start]) && !char.IsDigit(text[start]))
        {
            start++;
        }
        return text[..start] + T(text[start..]);
    }
}
