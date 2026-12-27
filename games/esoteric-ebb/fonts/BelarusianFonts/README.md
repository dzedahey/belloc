# Belarusian Fonts 1.2.2 для Esoteric Ebb

Асобны плагін для беларускай мовы. Ужывае Jost для інтэрфейсу і Literata для
рэплік і адказаў. Апісанні характарыстык паказвае прамым Jost Regular.
Захоўвае абрэзку тэксту на межах панэляў, падбірае памер загалоўкаў
і кароткіх подпісаў карткі, пакідае руны на закрытых палях.
Змена шрыфту ў меню не пераключае гэтую пару. Пры змене мовы плагін
аднаўляе зыходнае афармленне. Файлы захаванняў плагін не рэдагуе.

> Тэкст гульні чалавек яшчэ не вычытаў цалкам.
> Нейрапераклад: мадэль GPT-6.3 Astra High. Кіраўнік праекта: Віталь Аляхновіч. Пераклад прайшоў рэдактуру, і жывая вычытка працягваецца.

## Зборка

Праверана на Windows x64 у галінцы Steam `localization` версіі 1.3.5.31
з [BepInEx 6 для Unity IL2CPP, зборка 794](https://builds.bepinex.dev/projects/bepinex_be/794).
Патрэбны .NET SDK 8 з пакетам для зборкі пад .NET 6.
Перад зменамі зрабіце копію ранейшага загрузчыка з плагінамі і наладкамі.
Не змешвайце файлы розных версій BepInEx.

1. Запусціце гульню з BepInEx і зачыніце яе пасля з’яўлення меню.
   Загрузчык створыць бібліятэкі ў `BepInEx/interop`.
2. З кораня рэпазіторыя запусціце ў PowerShell наступныя каманды.

```powershell
$loader = (Resolve-Path -LiteralPath (Read-Host "Шлях да папкі BepInEx")).Path
dotnet build games/esoteric-ebb/fonts/BelarusianFonts/BelarusianFonts.csproj -c Release "-p:Loader=$loader" --artifacts-path local/esoteric-ebb/build/font-plugin/artifacts
```

З той самай зборкай гульні і BepInEx 794 атрымліваецца той самы DLL байт у байт: у ім няма PDB і лакальных шляхоў.

3. Скапіруйце `EsotericEbb.BelarusianFonts.dll` з падпапкі
   `artifacts/bin/BelarusianFonts/release` у `BepInEx/plugins/BelarusianFonts`.
4. Побач з DLL у падпапку `fonts` пакладзіце статычныя TTF з беларускай кірыліцай.
   Для кожнай сям’і патрэбныя чатыры файлы.

| Сям’я | Файлы |
| --- | --- |
| Jost | `Jost-Regular.ttf`, `Jost-Bold.ttf`, `Jost-Italic.ttf`, `Jost-BoldItalic.ttf` |
| Literata | `Literata-Regular.ttf`, `Literata-Bold.ttf`, `Literata-Italic.ttf`, `Literata-BoldItalic.ttf` |

У рэпазіторыі захоўваецца толькі код плагіна. Ён распаўсюджваецца па ліцэнзіі
GPL-3.0-or-later, як і інструменты belloc ([LICENSE](../../../../LICENSE)). Дзякуй аўтарам BepInEx,
Il2CppInterop, Jost і Literata. Загрузчык, бібліятэкі і шрыфты маюць свае ліцэнзіі.

## Праверка і адключэнне

Выберыце беларускую мову. У `BepInEx/LogOutput.log` праверце паведамленні
пра беларускія літары і гліфы ў TextMeshPro. Адкрыйце загрузку і размову.
Памер некаторых палёў задае гульня, таму доўгія подпісы варта правяраць асобна.

Каб адключыць плагін, зачыніце гульню і перанясіце папку `BelarusianFonts`
за межы `BepInEx/plugins`. Табліцы перакладу застануцца на месцы.
