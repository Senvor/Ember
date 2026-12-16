//! Colours, type and spacing. Same palette as v1 and Android (theme.py):
//! layered near-black, white text, light-grey secondary, Ember orange.

use gpui::{Hsla, Rgba, px, Pixels, rgb, rgba};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ThemeKind {
    Dark,
    Glass,
}

impl ThemeKind {
    pub fn from_setting(s: &str) -> Self {
        if s == "glass" { ThemeKind::Glass } else { ThemeKind::Dark }
    }
    pub fn setting(self) -> &'static str {
        match self {
            ThemeKind::Dark => "dark",
            ThemeKind::Glass => "glass",
        }
    }
}

#[derive(Debug, Clone, Copy)]
pub struct Palette {
    pub kind: ThemeKind,
    /// page background
    pub bg: Rgba,
    /// rail, player bar
    pub panel: Rgba,
    /// cards, tiles under hover
    pub card: Rgba,
    pub card_hi: Rgba,
    pub hover: Rgba,
    pub pressed: Rgba,
    pub line: Rgba,
    pub fg: Rgba,
    pub dim: Rgba,
    pub faint: Rgba,
    pub accent: Rgba,
    pub accent_hi: Rgba,
    pub on_accent: Rgba,
    pub skeleton: Rgba,
}

impl Palette {
    pub fn get(kind: ThemeKind) -> Self {
        match kind {
            ThemeKind::Dark => Self {
                kind,
                bg: rgb(0x121212),
                panel: rgb(0x181818),
                card: rgb(0x1f1f1f),
                card_hi: rgb(0x282828),
                hover: rgba(0xffffff12),
                pressed: rgba(0xffffff22),
                line: rgb(0x2a2a2a),
                fg: rgb(0xffffff),
                dim: rgb(0xb3b3b3),
                faint: rgb(0x8a8a8a),
                accent: rgb(0xff6a1a),
                accent_hi: rgb(0xff8a3d),
                on_accent: rgb(0x121212),
                skeleton: rgb(0x242424),
            },
            // Frosted panels over the blurred cover (the blur itself is drawn by the root).
            ThemeKind::Glass => Self {
                kind,
                bg: rgba(0x00000000),
                panel: rgba(0x0000006b),
                card: rgba(0xffffff0f),
                card_hi: rgba(0xffffff1a),
                hover: rgba(0xffffff1a),
                pressed: rgba(0xffffff2a),
                line: rgba(0xffffff1a),
                fg: rgb(0xffffff),
                dim: rgb(0xd6d6d6),
                faint: rgb(0xa8a8a8),
                accent: rgb(0xff6a1a),
                accent_hi: rgb(0xff8a3d),
                on_accent: rgb(0x121212),
                skeleton: rgba(0xffffff14),
            },
        }
    }
}

/// The spacing grid: everything is a multiple of 4 px.
pub mod space {
    use super::*;
    pub const XS: Pixels = px(4.);
    pub const S: Pixels = px(8.);
    pub const M: Pixels = px(12.);
    pub const L: Pixels = px(16.);
    pub const XL: Pixels = px(24.);
    pub const XXL: Pixels = px(32.);
    pub const PAGE: Pixels = px(32.);
}

/// Touch targets: 48 for every control, 56 for Play.
pub mod size {
    use super::*;
    pub const TARGET: Pixels = px(48.);
    pub const PLAY: Pixels = px(56.);
    pub const ICON: Pixels = px(24.);
    pub const RAIL: Pixels = px(72.);
    pub const BAR: Pixels = px(96.);
    pub const TILE: Pixels = px(168.);
}

/// Type scale.
pub mod text {
    use super::*;
    pub const DISPLAY: Pixels = px(30.);
    pub const TITLE: Pixels = px(20.);
    pub const BODY: Pixels = px(14.);
    pub const SMALL: Pixels = px(13.);
    pub const CAPTION: Pixels = px(12.);
    pub const UI_FONT: &str = "Space Grotesk";
    pub const MONO_FONT: &str = "JetBrains Mono";
}

pub fn hsla(c: Rgba) -> Hsla {
    c.into()
}

/// Mix a colour toward black by `amount` (0..1).
pub fn darken(c: Rgba, amount: f32) -> Rgba {
    Rgba { r: c.r * (1.0 - amount), g: c.g * (1.0 - amount), b: c.b * (1.0 - amount), a: c.a }
}

pub fn with_alpha(c: Rgba, a: f32) -> Rgba {
    Rgba { a, ..c }
}
