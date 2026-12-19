"""Centralized Cairn theme registry.

Every color used by the TUI comes from here, never hard-coded per screen.
Built on Textual's own `Theme`/`register_theme` system (see
`App.register_theme`, `App.theme`) rather than a parallel CSS-variable
mechanism, so screens reference colors as `$primary`, `$accent`, `$text-muted`,
etc. and persistence is just the selected theme's name.

Thirteen themes total. Slate/Black is Cairn's own bespoke default. The other
twelve reuse `background`/`foreground`/`accent`/`warning`(yellow)/`error`(red)/
`success`(green) verbatim from the Omarchy project's theme palettes
(github.com/basecamp/omarchy, `themes/<name>/colors.toml`) — "Solarized" is
not an Omarchy theme and uses the canonical Ethan Schoonover Solarized Dark
palette instead. `surface`/`panel`/`surface-elevated`/`border`/`text-muted`/
`selection-background` are not part of any source palette (Omarchy targets
terminal apps, not a layered UI chrome) — each is derived from that same
theme's own background/foreground/accent by blending toward white (dark
themes) or black (light themes) at fixed ratios, so every theme gets
visually distinct, theme-appropriate chrome without inventing new identity
colors.
"""

from __future__ import annotations

from textual.theme import Theme

DEFAULT_THEME_NAME = "slate-black"

# Slate/Black is the default Cairn identity: restrained, quiet, no green/black
# "generic terminal AI dashboard" look. Semantic status colors (success/
# warning/error) are muted and used sparingly, never as the brand accent.
SLATE_BLACK = Theme(
    name="slate-black",
    primary="#94A3B8",
    secondary="#CBD5E1",
    accent="#94A3B8",
    foreground="#E2E8F0",
    background="#0D1117",
    surface="#151A21",
    panel="#1C232D",
    warning="#B08968",
    error="#B86B6B",
    success="#6FA287",
    dark=True,
    variables={
        "surface-elevated": "#222B36",
        "border": "#303B49",
        "text-muted": "#718096",
        "selection-background": "#334155",
        "focus": "#CBD5E1",
    },
)

CATPPUCCIN = Theme(
    name="catppuccin",
    primary="#89B4FA",
    secondary="#BAC2DE",
    accent="#89B4FA",
    foreground="#CDD6F4",
    background="#1E1E2E",
    surface="#282837",
    panel="#313140",
    warning="#F9E2AF",
    error="#F38BA8",
    success="#A6E3A1",
    dark=True,
    variables={
        "surface-elevated": "#42424F",
        "border": "#44465A",
        "text-muted": "#8489A1",
        "selection-background": "#3C4867",
        "focus": "#89B4FA",
    },
)

CATPPUCCIN_LATTE = Theme(
    name="catppuccin-latte",
    primary="#1E66F5",
    secondary="#5C5F77",
    accent="#1E66F5",
    foreground="#4C4F69",
    background="#EFF1F5",
    surface="#E7E9EC",
    panel="#DFE1E5",
    warning="#DF8E1D",
    error="#D20F39",
    success="#40A02B",
    dark=False,
    variables={
        "surface-elevated": "#D2D4D8",
        "border": "#CBCDD6",
        "text-muted": "#9093A4",
        "selection-background": "#B4CAF5",
        "focus": "#1E66F5",
    },
)

EVERFOREST = Theme(
    name="everforest",
    primary="#7FBBB3",
    secondary="#D3C6AA",
    accent="#7FBBB3",
    foreground="#D3C6AA",
    background="#2D353B",
    surface="#363E44",
    panel="#3F464C",
    warning="#DBBC7F",
    error="#E67E80",
    success="#A7C080",
    dark=True,
    variables={
        "surface-elevated": "#4F555A",
        "border": "#525553",
        "text-muted": "#8D897B",
        "selection-background": "#445B5D",
        "focus": "#7FBBB3",
    },
)

FLEXOKI_LIGHT = Theme(
    name="flexoki-light",
    primary="#205EA6",
    secondary="#B7B5AC",
    accent="#205EA6",
    foreground="#100F0F",
    background="#FFFCF0",
    surface="#F6F3E8",
    panel="#EEECE0",
    warning="#D0A215",
    error="#D14D41",
    success="#879A39",
    dark=False,
    variables={
        "surface-elevated": "#E0DED3",
        "border": "#CAC8BE",
        "text-muted": "#74736E",
        "selection-background": "#C1D0DB",
        "focus": "#205EA6",
    },
)

GRUVBOX = Theme(
    name="gruvbox",
    primary="#7DAEA3",
    secondary="#D4BE98",
    accent="#7DAEA3",
    foreground="#D4BE98",
    background="#282828",
    surface="#323232",
    panel="#3A3A3A",
    warning="#D8A657",
    error="#EA6962",
    success="#A9B665",
    dark=True,
    variables={
        "surface-elevated": "#4A4A4A",
        "border": "#4E4941",
        "text-muted": "#8C7F69",
        "selection-background": "#404E4A",
        "focus": "#7DAEA3",
    },
)

KANAGAWA = Theme(
    name="kanagawa",
    primary="#7E9CD8",
    secondary="#C8C093",
    accent="#7E9CD8",
    foreground="#DCD7BA",
    background="#1F1F28",
    surface="#292932",
    panel="#32323A",
    warning="#C0A36E",
    error="#C34043",
    success="#76946A",
    dark=True,
    variables={
        "surface-elevated": "#43434A",
        "border": "#494748",
        "text-muted": "#8D8A7D",
        "selection-background": "#3A4259",
        "focus": "#7E9CD8",
    },
)

MATTE_BLACK = Theme(
    name="matte-black",
    primary="#E68E0D",
    secondary="#BEBEBE",
    accent="#E68E0D",
    foreground="#BEBEBE",
    background="#121212",
    surface="#1D1D1D",
    panel="#262626",
    warning="#B91C1C",
    error="#D35F5F",
    success="#FFC107",
    dark=True,
    variables={
        "surface-elevated": "#383838",
        "border": "#383838",
        "text-muted": "#767676",
        "selection-background": "#4D3511",
        "focus": "#E68E0D",
    },
)

NORD = Theme(
    name="nord",
    primary="#81A1C1",
    secondary="#E5E9E9",
    accent="#81A1C1",
    foreground="#D8DEE9",
    background="#2E3440",
    surface="#373D49",
    panel="#404550",
    warning="#EBCB8B",
    error="#BF616A",
    success="#A3BE8C",
    dark=True,
    variables={
        "surface-elevated": "#4F545F",
        "border": "#535965",
        "text-muted": "#9197A2",
        "selection-background": "#455364",
        "focus": "#81A1C1",
    },
)

RISTRETTO = Theme(
    name="ristretto",
    primary="#F38D70",
    secondary="#E6D9DB",
    accent="#F38D70",
    foreground="#E6D9DB",
    background="#2C2525",
    surface="#352F2F",
    panel="#3E3838",
    warning="#F9CC6C",
    error="#FD6883",
    success="#ADDA78",
    dark=True,
    variables={
        "surface-elevated": "#4E4848",
        "border": "#554D4D",
        "text-muted": "#988D8F",
        "selection-background": "#64423A",
        "focus": "#F38D70",
    },
)

ROSE_PINE = Theme(
    name="rose-pine",
    primary="#56949F",
    secondary="#575279",
    accent="#56949F",
    foreground="#575279",
    background="#FAF4ED",
    surface="#F1EBE5",
    panel="#EAE4DE",
    warning="#EA9D34",
    error="#B4637A",
    success="#286983",
    dark=False,
    variables={
        "surface-elevated": "#DCD7D1",
        "border": "#D6D0D3",
        "text-muted": "#9B96AA",
        "selection-background": "#CCD9D7",
        "focus": "#56949F",
    },
)

SOLARIZED = Theme(
    name="solarized",
    primary="#268BD2",
    secondary="#EEE8D5",
    accent="#268BD2",
    foreground="#839496",
    background="#002B36",
    surface="#0B353F",
    panel="#163D47",
    warning="#B58900",
    error="#DC322F",
    success="#859900",
    dark=True,
    variables={
        "surface-elevated": "#294D56",
        "border": "#1D424B",
        "text-muted": "#4C686E",
        "selection-background": "#0B4662",
        "focus": "#268BD2",
    },
)

TOKYO_NIGHT = Theme(
    name="tokyo-night",
    primary="#7AA2F7",
    secondary="#787C99",
    accent="#7AA2F7",
    foreground="#A9B1D6",
    background="#1A1B26",
    surface="#242530",
    panel="#2D2E38",
    warning="#E0AF68",
    error="#F7768E",
    success="#9ECE6A",
    dark=True,
    variables={
        "surface-elevated": "#3F3F49",
        "border": "#393C4D",
        "text-muted": "#6D728C",
        "selection-background": "#354161",
        "focus": "#7AA2F7",
    },
)

CAIRN_THEMES: list[Theme] = [
    SLATE_BLACK,
    CATPPUCCIN,
    CATPPUCCIN_LATTE,
    EVERFOREST,
    FLEXOKI_LIGHT,
    GRUVBOX,
    KANAGAWA,
    MATTE_BLACK,
    NORD,
    RISTRETTO,
    ROSE_PINE,
    SOLARIZED,
    TOKYO_NIGHT,
]

# Display label (design doc / Settings copy) for each theme name -- the
# Textual `Theme.name` stays a stable, lowercase, hyphenated identifier
# (persisted in `WorkspaceConfig.theme`), independent of the human-facing
# label shown in onboarding/Settings.
THEME_DISPLAY_NAMES: dict[str, str] = {
    "slate-black": "Slate / Black",
    "catppuccin": "Catppuccin",
    "catppuccin-latte": "Catppuccin Latte",
    "everforest": "Everforest",
    "flexoki-light": "Flexoki Light",
    "gruvbox": "Gruvbox",
    "kanagawa": "Kanagawa",
    "matte-black": "Matte Black",
    "nord": "Nord",
    "ristretto": "Ristretto",
    "rose-pine": "Rose Pine",
    "solarized": "Solarized",
    "tokyo-night": "Tokyo Night",
}


def display_name(theme_name: str) -> str:
    """Human-facing label for a registered theme name, falling back to the
    raw name itself for forward-compat with a theme this version doesn't
    know the display label for."""
    return THEME_DISPLAY_NAMES.get(theme_name, theme_name)


def register_all(app: object) -> None:
    """Register every Cairn theme on an App instance (duck-typed to avoid an
    import-time dependency cycle with `cairn.tui.app`)."""
    for theme in CAIRN_THEMES:
        app.register_theme(theme)  # type: ignore[attr-defined]
