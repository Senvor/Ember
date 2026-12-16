//! Icons and fonts, compiled into the binary (no files to ship next to it).

use std::borrow::Cow;

use gpui::{AssetSource, SharedString};

macro_rules! icons {
    ($($name:literal),* $(,)?) => {
        const ICONS: &[(&str, &[u8])] = &[
            $((concat!("icons/", $name, ".svg"), include_bytes!(concat!("../assets/icons/", $name, ".svg")))),*
        ];
    };
}

icons!(
    "chevron_down", "chevron_up", "close", "collapse", "expand", "fullscreen", "fullscreen_exit",
    "heart", "heart_fill", "home", "home_outline", "library", "library_fill", "lyrics", "miniplayer",
    "more", "next", "note", "offline", "pause", "person", "play", "prev", "queue", "refresh", "repeat",
    "repeat_one", "search", "shuffle", "theme", "volume", "volume_low", "volume_off",
);

pub struct Assets;

impl AssetSource for Assets {
    fn load(&self, path: &str) -> anyhow::Result<Option<Cow<'static, [u8]>>> {
        Ok(ICONS.iter().find(|(p, _)| *p == path).map(|(_, b)| Cow::Borrowed(*b)))
    }

    fn list(&self, path: &str) -> anyhow::Result<Vec<SharedString>> {
        Ok(ICONS.iter().filter(|(p, _)| p.starts_with(path)).map(|(p, _)| SharedString::from(*p)).collect())
    }
}

pub const FONTS: &[&[u8]] = &[
    include_bytes!("../../../../assets/fonts/SpaceGrotesk-Medium.ttf"),
    include_bytes!("../../../../assets/fonts/SpaceGrotesk-Bold.ttf"),
    include_bytes!("../../../../assets/fonts/JetBrainsMono-Medium.ttf"),
];

pub const LOGO_PNG: &[u8] = include_bytes!("../../../../assets/logo-64.png");
