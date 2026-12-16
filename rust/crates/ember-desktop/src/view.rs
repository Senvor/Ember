//! Drawing: the rail, Home, the player bar and Now Playing.
//!
//! Layout rules: everything sits on a 4 px grid, every control is at least a
//! 48 px target and Play is 56 px, controls are icons only (titles are the
//! only words), and every line of text truncates instead of clipping.

use std::time::Duration;

use ember_core::home::{Shelf, ShelfKey};
use ember_core::model::format_duration;
use ember_core::queue::Repeat;
use gpui::prelude::*;
use gpui::{
    Animation, AnimationExt, AnyElement, ClickEvent, Context, Div, ElementId, FontWeight, MouseButton, MouseDownEvent,
    MouseMoveEvent, ObjectFit, Rgba, SharedString, Stateful, Transformation, Window, canvas, div, ease_in_out,
    ease_out_quint, img, linear_color_stop, linear_gradient, percentage, px, relative, rgb, rgba, svg,
};

use crate::app::*;
use crate::theme::{self, Palette, ThemeKind, size, space, text};

pub const NP_SLIDE: Duration = Duration::from_millis(320);

/// A tooltip naming an icon-only control.
pub struct Tip(pub SharedString);

impl Render for Tip {
    fn render(&mut self, _: &mut Window, _: &mut Context<Self>) -> impl IntoElement {
        div()
            .px(space::S)
            .py(space::XS)
            .rounded(px(6.))
            .bg(rgb(0x2a2a2a))
            .border_1()
            .border_color(rgb(0x3a3a3a))
            .text_color(rgb(0xffffff))
            .text_size(text::CAPTION)
            .font_family(text::UI_FONT)
            .child(self.0.clone())
    }
}

fn icon(name: &str, sz: gpui::Pixels, color: Rgba) -> gpui::Svg {
    svg().path(format!("icons/{name}.svg")).size(sz).flex_none().text_color(color)
}

/// A round icon-only button with a 48 px target.
fn icon_button(id: impl Into<ElementId>, name: &str, tip: &'static str, pal: &Palette, active: bool) -> Stateful<Div> {
    let color = if active { pal.accent } else { pal.dim };
    let fg = pal.fg;
    div()
        .id(id)
        .size(size::TARGET)
        .flex_none()
        .flex()
        .items_center()
        .justify_center()
        .rounded_full()
        .cursor_pointer()
        .group("ib")
        .hover(|s| s.bg(rgba(0xffffff14)))
        .active(|s| s.bg(rgba(0xffffff24)))
        .child(
            svg()
                .path(format!("icons/{name}.svg"))
                .size(size::ICON)
                .flex_none()
                .text_color(color)
                .group_hover("ib", move |s| s.text_color(if active { color } else { fg })),
        )
        .tooltip(move |_, cx| cx.new(|_| Tip(tip.into())).into())
}

/// The big round Play/Pause: 56 px, filled.
fn play_button(id: impl Into<ElementId>, playing: bool, loading: bool, bg: Rgba, fg: Rgba, sz: gpui::Pixels) -> Stateful<Div> {
    let tip = if playing { "Pause" } else { "Play" };
    let glyph: AnyElement = if loading {
        svg()
            .path("icons/refresh.svg")
            .size(px(24.))
            .text_color(fg)
            .with_animation("spin", Animation::new(Duration::from_millis(900)).repeat(), |s, d| {
                s.with_transformation(Transformation::rotate(percentage(d)))
            })
            .into_any_element()
    } else {
        icon(if playing { "pause" } else { "play" }, px(28.), fg).into_any_element()
    };
    div()
        .id(id)
        .size(sz)
        .flex_none()
        .flex()
        .items_center()
        .justify_center()
        .rounded_full()
        .bg(bg)
        .cursor_pointer()
        .hover(|s| s.opacity(0.9))
        .active(|s| s.opacity(0.75))
        .child(glyph)
        .tooltip(move |_, cx| cx.new(|_| Tip(tip.into())).into())
}

impl EmberApp {
    fn mono(&self) -> Div {
        div().font_family(text::MONO_FONT).text_size(text::CAPTION).text_color(self.pal.dim)
    }

    /// A slider (seek or volume). `frac` 0..1; the bounds are recorded for dragging.
    fn slider(&self, id: &'static str, frac: f32, cell: std::rc::Rc<std::cell::Cell<gpui::Bounds<gpui::Pixels>>>, dragging: bool, fill: Rgba) -> Stateful<Div> {
        let pal = self.pal;
        let frac = frac.clamp(0.0, 1.0);
        div()
            .id(id)
            .group(id)
            .relative()
            .h(px(20.))
            .flex_1()
            .min_w(px(40.))
            .cursor_pointer()
            .child(canvas(move |b, _, _| cell.set(b), |_, _, _, _| {}).absolute().size_full())
            .child(div().absolute().left_0().right_0().top(px(8.)).h(px(4.)).rounded_full().bg(rgba(0xffffff2e)))
            .child(
                div()
                    .absolute()
                    .left_0()
                    .top(px(8.))
                    .h(px(4.))
                    .w(relative(frac))
                    .rounded_full()
                    .bg(if dragging { pal.accent } else { fill })
                    .group_hover(id, move |s| s.bg(pal.accent)),
            )
            .child(
                div()
                    .absolute()
                    .top(px(4.))
                    .left(relative(frac))
                    .ml(px(-6.))
                    .size(px(12.))
                    .rounded_full()
                    .bg(pal.fg)
                    .opacity(if dragging { 1. } else { 0. })
                    .group_hover(id, |s| s.opacity(1.)),
            )
    }

    fn frac_at(cell: &std::rc::Rc<std::cell::Cell<gpui::Bounds<gpui::Pixels>>>, x: gpui::Pixels) -> f32 {
        let b = cell.get();
        if b.size.width <= px(0.) {
            return 0.0;
        }
        ((x - b.origin.x) / b.size.width).clamp(0.0, 1.0)
    }

    fn on_drag_move(&mut self, e: &MouseMoveEvent, _: &mut Window, cx: &mut Context<Self>) {
        match self.drag {
            Some(Drag::Seek { np, .. }) => {
                let cell = if np { self.np_seek_bounds.clone() } else { self.seek_bounds.clone() };
                self.drag = Some(Drag::Seek { np, frac: Self::frac_at(&cell, e.position.x) });
                cx.notify();
            }
            Some(Drag::Volume) => {
                let f = Self::frac_at(&self.vol_bounds.clone(), e.position.x);
                self.set_volume(f);
                cx.notify();
            }
            None => {}
        }
    }

    fn on_drag_end(&mut self, _: &gpui::MouseUpEvent, _: &mut Window, cx: &mut Context<Self>) {
        match self.drag.take() {
            Some(Drag::Seek { frac, .. }) => self.seek_frac(frac),
            Some(Drag::Volume) => self.save_settings(),
            None => return,
        }
        cx.notify();
    }

    // ---------------------------------------------------------------- rail

    fn rail(&mut self, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let fs = self.fullscreen;
        let glass = pal.kind == ThemeKind::Glass;
        div()
            .w(size::RAIL)
            .h_full()
            .flex_none()
            .flex()
            .flex_col()
            .items_center()
            .py(space::L)
            .gap(space::S)
            .bg(pal.panel)
            .border_r_1()
            .border_color(pal.line)
            .child(
                div()
                    .size(size::TARGET)
                    .flex()
                    .items_center()
                    .justify_center()
                    .mb(space::S)
                    .child(img(std::sync::Arc::new(gpui::Image::from_bytes(gpui::ImageFormat::Png, crate::assets::LOGO_PNG.to_vec()))).size(px(32.))),
            )
            .child(
                // Home: the only page in this milestone; the bar marks where you are.
                div()
                    .relative()
                    .child(div().absolute().left(px(-12.)).top(px(12.)).w(px(4.)).h(px(24.)).rounded_full().bg(pal.accent))
                    .child(icon_button("nav-home", "home", "Home", &pal, true).on_click(cx.listener(|this, _: &ClickEvent, _, cx| {
                        this.np.open.then(|| this.set_np(false, cx));
                        this.home_scroll.set_offset(gpui::point(px(0.), px(0.)));
                        cx.notify();
                    }))),
            )
            .child(div().flex_1())
            .when_some(self.update.clone(), |el, (ver, url)| {
                el.child(
                    div()
                        .relative()
                        .child(icon_button("update", "refresh", "Update available", &pal, true).on_click(move |_, _, cx| cx.open_url(&url)))
                        .child(div().absolute().top(px(10.)).right(px(10.)).size(px(8.)).rounded_full().bg(pal.accent))
                        .id(SharedString::from(ver)),
                )
            })
            .child(icon_button("theme", "theme", if glass { "Dark theme" } else { "Glass theme" }, &pal, glass).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.toggle_theme(cx))))
            .child(
                icon_button("fullscreen", if fs { "fullscreen_exit" } else { "fullscreen" }, if fs { "Exit full screen (Esc)" } else { "Full screen (F11)" }, &pal, false)
                    .on_click(cx.listener(|this, _: &ClickEvent, w, cx| this.toggle_fullscreen(w, cx))),
            )
    }

    // ---------------------------------------------------------------- Home

    fn home(&mut self, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let busy = self.home_busy();
        let mut col = div()
            .flex()
            .flex_col()
            .w_full()
            .px(space::PAGE)
            .pt(px(28.))
            .pb(space::XXL)
            .gap(px(40.))
            .child(
                div()
                    .flex()
                    .items_center()
                    .justify_between()
                    .h(size::TARGET)
                    .child(div().text_size(text::DISPLAY).font_weight(FontWeight::BOLD).truncate().child(greeting()))
                    .child({
                        let b = icon_button("refresh-home", "refresh", "Refresh", &pal, false);
                        let b = if busy {
                            b.child(div()).with_animation("refresh-spin", Animation::new(Duration::from_millis(900)).repeat(), |el, d| el.opacity(0.4 + 0.6 * (1.0 - (d * 2.0 - 1.0).abs()))).into_any_element()
                        } else {
                            b.on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.load_home(true, cx))).into_any_element()
                        };
                        b
                    }),
            )
            .child(self.daily_card(cx));
        let mut shown = 0;
        for key in ShelfKey::SHELVES {
            let st = self.shelves.get(&key);
            let loading = st.is_some_and(|s| s.loading);
            let shelf = st.and_then(|s| s.shelf.clone());
            match shelf {
                Some(s) if !s.is_empty() => {
                    shown += 1;
                    col = col.child(self.shelf_view(&s, cx));
                }
                None if loading => {
                    shown += 1;
                    col = col.child(self.skeleton_shelf(key));
                }
                _ => {}
            }
        }
        if shown == 0 && !busy {
            col = col.child(
                div()
                    .flex()
                    .flex_col()
                    .items_center()
                    .gap(space::M)
                    .py(px(64.))
                    .child(icon("offline", px(40.), pal.faint))
                    .child(div().text_size(text::TITLE).font_weight(FontWeight::BOLD).child("Nothing here yet"))
                    .child(div().text_color(pal.dim).child("Check your connection, then refresh")),
            );
        }
        div().id("home-scroll").size_full().overflow_y_scroll().track_scroll(&self.home_scroll).child(col)
    }

    fn daily_card(&mut self, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let st = self.shelves.get(&ShelfKey::Daily);
        let loading = st.is_some_and(|s| s.loading);
        let tracks = st.and_then(|s| s.shelf.as_ref()).map(|s| s.tracks.clone()).unwrap_or_default();
        let n = tracks.len();
        let sub = if n > 0 {
            if self.core.taste.has_history() { format!("{} \u{b7} from your plays", ember_core::model::songs(n)) } else { format!("{} \u{b7} popular songs to start you off", ember_core::model::songs(n)) }
        } else if loading {
            "Mixing your songs\u{2026}".to_string()
        } else {
            "Couldn't make your mix. Check your connection and refresh".to_string()
        };
        // 2x2 mosaic of the first covers
        let mut mosaic = div().size(px(176.)).flex_none().flex().flex_wrap().rounded(px(8.)).overflow_hidden().bg(pal.skeleton);
        for (i, t) in tracks.iter().take(4).enumerate() {
            let c = self.cover(&t.art(226), 176, cx);
            let r = px(8.);
            mosaic = mosaic.child(div().size(px(88.)).bg(pal.skeleton).when_some(c, move |d, c| {
                let im = img(c).size_full().object_fit(ObjectFit::Cover);
                let im = match i {
                    0 => im.rounded_tl(r),
                    1 => im.rounded_tr(r),
                    2 => im.rounded_bl(r),
                    _ => im.rounded_br(r),
                };
                d.child(im)
            }));
        }
        let mosaic: AnyElement = if n == 0 && loading {
            mosaic
                .with_animation("daily-pulse", Animation::new(Duration::from_millis(1400)).repeat().with_easing(ease_in_out), |el, d| el.opacity(0.45 + 0.55 * (1.0 - (d * 2.0 - 1.0).abs())))
                .into_any_element()
        } else if n == 0 {
            mosaic.items_center().justify_center().child(icon("note", px(48.), pal.faint)).into_any_element()
        } else {
            mosaic.into_any_element()
        };
        div()
            .id("daily")
            .flex()
            .gap(space::XL)
            .p(space::XL)
            .rounded(px(12.))
            .bg(pal.card)
            .border_1()
            .border_color(pal.line)
            .child(mosaic)
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .flex()
                    .flex_col()
                    .justify_between()
                    .child(
                        div()
                            .flex()
                            .flex_col()
                            .gap(space::XS)
                            .child(div().text_size(text::CAPTION).font_weight(FontWeight::BOLD).text_color(pal.accent).child("DAILY MIX"))
                            .child(div().text_size(px(28.)).font_weight(FontWeight::BOLD).truncate().child("Made for today"))
                            .child(div().text_size(text::SMALL).text_color(pal.dim).truncate().child(sub)),
                    )
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(space::S)
                            .child(if n > 0 {
                                play_button("daily-play", false, false, pal.accent, pal.on_accent, size::PLAY).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.play_shelf(ShelfKey::Daily, 0, false, cx))).into_any_element()
                            } else {
                                div().size(size::PLAY).rounded_full().bg(pal.skeleton).flex().items_center().justify_center().child(icon("play", px(28.), pal.faint)).into_any_element()
                            })
                            .when(n > 0, |d| d.child(icon_button("daily-shuffle", "shuffle", "Shuffle", &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.play_shelf(ShelfKey::Daily, 0, true, cx))))),
                    ),
            )
    }

    fn shelf_header(&self, title: String, sub: String, key: ShelfKey, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        div()
            .flex()
            .items_center()
            .justify_between()
            .gap(space::L)
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .flex()
                    .flex_col()
                    .gap(px(2.))
                    .child(div().text_size(text::TITLE).font_weight(FontWeight::BOLD).truncate().child(title))
                    .when(!sub.is_empty(), |d| d.child(div().text_size(text::SMALL).text_color(pal.dim).truncate().child(sub))),
            )
            .child(
                // Play all: icon only, at the right edge of the title row.
                div()
                    .id(("play-all", key as usize))
                    .size(size::TARGET)
                    .flex_none()
                    .flex()
                    .items_center()
                    .justify_center()
                    .rounded_full()
                    .cursor_pointer()
                    .hover(|s| s.bg(rgba(0xffffff14)))
                    .active(|s| s.bg(rgba(0xffffff24)))
                    .child(div().size(px(36.)).rounded_full().bg(pal.fg).flex().items_center().justify_center().child(icon("play", px(22.), rgb(0x121212))))
                    .tooltip(|_, cx| cx.new(|_| Tip("Play all".into())).into())
                    .on_click(cx.listener(move |this, _: &ClickEvent, _, cx| this.play_shelf(key, 0, false, cx))),
            )
    }

    fn shelf_view(&mut self, s: &Shelf, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let key = s.key;
        let mut row = div()
            .id(("row", key as usize))
            .flex()
            .gap(space::S)
            .mx(px(-8.))
            .overflow_x_scroll()
            .restrict_scroll_to_axis();
        if key == ShelfKey::Artists {
            for (i, a) in s.artists.iter().enumerate() {
                let c = self.cover(&ember_core::model::art_url(&a.thumb, "", 336), 336, cx);
                row = row.child(
                    div()
                        .id(("artist", i))
                        .group("artist-tile")
                        .flex_none()
                        .w(size::TILE + px(16.))
                        .p(space::S)
                        .flex()
                        .flex_col()
                        .items_center()
                        .gap(space::M)
                        .rounded(px(8.))
                        .cursor_pointer()
                        .hover(|st| st.bg(rgba(0xffffff0f)))
                        .active(|st| st.bg(rgba(0xffffff1a)))
                        .child(
                            div()
                                .size(size::TILE)
                                .rounded_full()
                                .overflow_hidden()
                                .bg(pal.skeleton)
                                .flex()
                                .items_center()
                                .justify_center()
                                .child(match c {
                                    Some(c) => img(c).size_full().rounded_full().object_fit(ObjectFit::Cover).into_any_element(),
                                    None => icon("person", px(56.), pal.faint).into_any_element(),
                                }),
                        )
                        .child(div().w_full().text_center().font_weight(FontWeight::BOLD).truncate().child(a.name.clone()))
                        .tooltip({
                            let n: SharedString = a.name.clone().into();
                            move |_, cx| cx.new(|_| Tip(n.clone())).into()
                        })
                        .on_click(cx.listener(move |this, _: &ClickEvent, _, cx| this.play_artist(i, cx))),
                );
            }
        } else {
            for (i, t) in s.tracks.iter().enumerate().take(20) {
                let c = self.cover(&t.art(336), 336, cx);
                let group: SharedString = format!("tile-{}-{i}", key as usize).into();
                row = row.child(
                    div()
                        .id(("tile", (key as usize) * 1000 + i))
                        .group(group.clone())
                        .flex_none()
                        .w(size::TILE + px(16.))
                        .p(space::S)
                        .flex()
                        .flex_col()
                        .gap(space::S)
                        .rounded(px(8.))
                        .cursor_pointer()
                        .hover(|st| st.bg(rgba(0xffffff0f)))
                        .active(|st| st.bg(rgba(0xffffff1a)))
                        .child(
                            div()
                                .relative()
                                .size(size::TILE)
                                .rounded(px(6.))
                                .overflow_hidden()
                                .bg(pal.skeleton)
                                .flex()
                                .items_center()
                                .justify_center()
                                .child(match c {
                                    Some(c) => img(c).absolute().inset_0().size_full().rounded(px(6.)).object_fit(ObjectFit::Cover).into_any_element(),
                                    None => icon("note", px(40.), pal.faint).into_any_element(),
                                })
                                .child(
                                    div()
                                        .absolute()
                                        .right(space::S)
                                        .bottom(space::S)
                                        .size(size::TARGET)
                                        .rounded_full()
                                        .bg(pal.accent)
                                        .flex()
                                        .items_center()
                                        .justify_center()
                                        .shadow_md()
                                        .opacity(0.)
                                        .group_hover(group, |st| st.opacity(1.))
                                        .child(icon("play", px(26.), pal.on_accent)),
                                ),
                        )
                        .child(
                            div()
                                .flex()
                                .flex_col()
                                .gap(px(2.))
                                .child(div().font_weight(FontWeight::BOLD).truncate().child(t.title.clone()))
                                .child(div().text_size(text::SMALL).text_color(pal.dim).truncate().child(t.artist.clone())),
                        )
                        .tooltip({
                            let n: SharedString = format!("{} \u{2014} {}", t.title, t.artist).into();
                            move |_, cx| cx.new(|_| Tip(n.clone())).into()
                        })
                        .on_click(cx.listener(move |this, _: &ClickEvent, _, cx| this.play_shelf(key, i, false, cx))),
                );
            }
        }
        div().flex().flex_col().gap(space::M).child(self.shelf_header(s.title.clone(), s.sub.clone(), key, cx)).child(row)
    }

    fn skeleton_shelf(&self, key: ShelfKey) -> impl IntoElement {
        let pal = self.pal;
        let (title, _) = key.labels();
        let mut row = div().flex().gap(space::S).mx(px(-8.)).overflow_hidden();
        for i in 0..8 {
            row = row.child(
                div()
                    .flex_none()
                    .w(size::TILE + px(16.))
                    .p(space::S)
                    .flex()
                    .flex_col()
                    .gap(space::S)
                    .child(div().size(size::TILE).rounded(if key == ShelfKey::Artists { px(84.) } else { px(6.) }).bg(pal.skeleton))
                    .child(div().h(px(14.)).w(px(120.)).rounded(px(4.)).bg(pal.skeleton))
                    .child(div().h(px(12.)).w(px(80.)).rounded(px(4.)).bg(pal.skeleton))
                    .with_animation(("sk", (key as usize) * 100 + i), Animation::new(Duration::from_millis(1400)).repeat().with_easing(ease_in_out), |el, d| el.opacity(0.45 + 0.55 * (1.0 - (d * 2.0 - 1.0).abs()))),
            );
        }
        div()
            .flex()
            .flex_col()
            .gap(space::M)
            .child(div().h(size::TARGET).flex().items_center().text_size(text::TITLE).font_weight(FontWeight::BOLD).text_color(pal.faint).child(title))
            .child(row)
    }

    // ---------------------------------------------------------------- player bar

    fn times(&self) -> (String, String, f32) {
        let pos = match self.drag {
            Some(Drag::Seek { frac, .. }) => self.duration().map(|d| d.mul_f32(frac)).unwrap_or_default(),
            _ => self.position(),
        };
        let dur = self.duration();
        let frac = match (self.drag, dur) {
            (Some(Drag::Seek { frac, .. }), _) => frac,
            (_, Some(d)) if d.as_secs_f32() > 0.0 => pos.as_secs_f32() / d.as_secs_f32(),
            _ => 0.0,
        };
        (format_duration(pos.as_secs() as u32), dur.map(|d| format_duration(d.as_secs() as u32)).unwrap_or_else(|| "0:00".into()), frac)
    }

    fn controls(&self, prefix: &'static str, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let rep = self.repeat();
        let (play_bg, play_fg) = (pal.fg, rgb(0x121212));
        div()
            .flex()
            .items_center()
            .justify_center()
            .gap(space::M)
            .child(icon_button(SharedString::from(format!("{prefix}-shuffle")), "shuffle", "Shuffle", &pal, self.queue.shuffle).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.toggle_shuffle(cx))))
            .child(icon_button(SharedString::from(format!("{prefix}-prev")), "prev", "Previous", &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.prev(cx))))
            .child(play_button(SharedString::from(format!("{prefix}-play")), self.is_playing(), self.is_loading(), play_bg, play_fg, size::PLAY).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.toggle_play(cx))))
            .child(icon_button(SharedString::from(format!("{prefix}-next")), "next", "Next", &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.next(cx))))
            .child(
                icon_button(SharedString::from(format!("{prefix}-repeat")), if rep == Repeat::One { "repeat_one" } else { "repeat" }, match rep { Repeat::Off => "Repeat", Repeat::All => "Repeat one", Repeat::One => "Repeat off" }, &pal, rep != Repeat::Off)
                    .on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.cycle_repeat(cx))),
            )
    }

    fn progress(&self, np: bool, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let (cur, total, frac) = self.times();
        let cell = if np { self.np_seek_bounds.clone() } else { self.seek_bounds.clone() };
        let dragging = matches!(self.drag, Some(Drag::Seek { np: n, .. }) if n == np);
        let has = self.now.is_some();
        let slider = self.slider(if np { "np-seek" } else { "seek" }, frac, cell.clone(), dragging, pal.fg).on_mouse_down(
            MouseButton::Left,
            cx.listener(move |this, e: &MouseDownEvent, _, cx| {
                if this.now.is_some() {
                    this.drag = Some(Drag::Seek { np, frac: Self::frac_at(&cell, e.position.x) });
                    cx.notify();
                }
            }),
        );
        if np {
            div()
                .w_full()
                .flex()
                .flex_col()
                .gap(px(2.))
                .child(slider.w_full())
                .child(div().flex().justify_between().child(self.mono().child(cur)).child(self.mono().child(total)))
        } else {
            div()
                .w_full()
                .flex()
                .items_center()
                .gap(space::S)
                .child(self.mono().w(px(44.)).flex_none().text_right().child(if has { cur } else { "0:00".into() }))
                .child(slider)
                .child(self.mono().w(px(44.)).flex_none().child(if has { total } else { "0:00".into() }))
        }
    }

    fn player_bar(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let vw = f32::from(window.viewport_size().width);
        let center_w = (vw * 0.4).clamp(360., 640.);
        let now = self.now.as_ref().map(|n| (n.track.clone(), n.liked, n.error.clone()));
        let cover = now.as_ref().and_then(|(t, _, _)| {
            let u = t.art(226);
            Some(u)
        });
        let cover = cover.and_then(|u| self.cover(&u, 112, cx));
        let vol = self.muted_volume.map(|_| 0.0).unwrap_or(self.engine.volume());
        let vol_icon = if vol <= 0.001 { "volume_off" } else if vol < 0.5 { "volume_low" } else { "volume" };
        let vol_drag = self.drag == Some(Drag::Volume);
        let vcell = self.vol_bounds.clone();

        let left = div()
            .flex_1()
            .min_w_0()
            .flex()
            .items_center()
            .gap(space::M)
            .child(
                div()
                    .id("bar-cover")
                    .size(px(56.))
                    .flex_none()
                    .rounded(px(6.))
                    .overflow_hidden()
                    .bg(pal.skeleton)
                    .flex()
                    .items_center()
                    .justify_center()
                    .cursor_pointer()
                    .child(match cover {
                        Some(c) => img(c).size_full().rounded(px(6.)).object_fit(ObjectFit::Cover).into_any_element(),
                        None => icon("note", px(24.), pal.faint).into_any_element(),
                    })
                    .on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.set_np(true, cx))),
            )
            .child(match &now {
                Some((t, _, err)) => div()
                    .id("bar-title")
                    .flex_shrink(1.)
                    .min_w_0()
                    .flex()
                    .flex_col()
                    .gap(px(2.))
                    .cursor_pointer()
                    .child(div().font_weight(FontWeight::BOLD).truncate().child(t.title.clone()))
                    .child(div().text_size(text::SMALL).text_color(if err.is_some() { pal.accent } else { pal.dim }).truncate().child(err.clone().unwrap_or_else(|| t.artist.clone())))
                    .on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.set_np(true, cx)))
                    .into_any_element(),
                None => div().flex_1().min_w_0().text_color(pal.dim).truncate().child("Pick something to play").into_any_element(),
            })
            .when_some(now.as_ref().map(|n| n.1), |el, liked| {
                el.child(icon_button("bar-like", if liked { "heart_fill" } else { "heart" }, if liked { "Remove from Liked Songs" } else { "Add to Liked Songs" }, &pal, liked).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.toggle_like(cx))))
            });

        let center = div().w(px(center_w)).flex_none().flex().flex_col().items_center().gap(px(2.)).child(self.controls("bar", cx)).child(self.progress(false, cx));

        let right = div()
            .flex_1()
            .min_w_0()
            .flex()
            .items_center()
            .justify_end()
            .gap(space::XS)
            .child(icon_button("bar-lyrics", "lyrics", "Lyrics", &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| {
                this.set_tab(NpTab::Lyrics, cx);
                this.set_np(true, cx);
            })))
            .child(icon_button("bar-queue", "queue", "Up next", &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| {
                this.set_tab(NpTab::UpNext, cx);
                this.set_np(true, cx);
            })))
            .child(icon_button("bar-mute", vol_icon, if vol <= 0.001 { "Unmute" } else { "Mute" }, &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| {
                this.toggle_mute();
                cx.notify();
            })))
            .child(
                div().w(px(104.)).flex_none().flex().child(self.slider("volume", vol, vcell.clone(), vol_drag, pal.fg).on_mouse_down(
                    MouseButton::Left,
                    cx.listener(move |this, e: &MouseDownEvent, _, cx| {
                        this.drag = Some(Drag::Volume);
                        let f = Self::frac_at(&vcell, e.position.x);
                        this.set_volume(f);
                        cx.notify();
                    }),
                )),
            )
            .child(icon_button("bar-open", "chevron_up", "Now Playing (Ctrl+N)", &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.set_np(true, cx))));

        div()
            .h(size::BAR)
            .flex_none()
            .flex()
            .items_center()
            .gap(space::L)
            .px(space::L)
            .bg(pal.panel)
            .border_t_1()
            .border_color(pal.line)
            .child(left)
            .child(center)
            .child(right)
    }

    // ---------------------------------------------------------------- Now Playing

    fn now_playing(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let vp = window.viewport_size();
        let (vw, vh) = (f32::from(vp.width), f32::from(vp.height));
        let side = vw >= 1100.;
        let side_w = if vw >= 1500. { 440. } else { 380. };
        let pad = if vw >= 1500. { 64. } else { 48. };
        let left_w = vw - pad * 2. - if side { side_w + pad } else { 0. };
        // 72 top bar + 32 bottom + title 56 + progress 44 + controls 56 + 3 gaps of 24
        let art = (vh - 72. - 32. - 56. - 44. - 56. - 72.).min(left_w).clamp(160., 600.);
        let now = self.now.as_ref().map(|n| (n.track.clone(), n.liked));
        let Some((t, liked)) = now else { return div().into_any_element() };
        let cover = self.cover(&t.art(544), 544, cx);
        let accent = self.backdrop.as_ref().filter(|b| b.0 == t.id).map(|b| b.2).unwrap_or(rgb(0x3a2418));
        let fs = self.fullscreen;
        let open = self.np.open;

        let bg: AnyElement = match (pal.kind, self.backdrop.as_ref().filter(|b| b.0 == t.id)) {
            (ThemeKind::Glass, Some((_, b, _))) => div()
                .absolute()
                .inset_0()
                .child(img(b.clone()).size_full().object_fit(ObjectFit::Cover))
                .child(div().absolute().inset_0().bg(rgba(0x0000008c)))
                .into_any_element(),
            _ => div()
                .absolute()
                .inset_0()
                .bg(linear_gradient(180., linear_color_stop(theme::darken(accent, 0.15), 0.), linear_color_stop(rgb(0x121212), 0.85)))
                .into_any_element(),
        };

        let info = div()
            .w(px(art))
            .flex()
            .items_center()
            .gap(space::M)
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .flex()
                    .flex_col()
                    .gap(space::XS)
                    .child(div().text_size(px(26.)).font_weight(FontWeight::BOLD).truncate().child(t.title.clone()))
                    .child(div().text_size(px(16.)).text_color(pal.dim).truncate().child(t.artist.clone())),
            )
            // -12: the icon (not its 48 px target) lines up with the cover's edge
            .child(icon_button("np-like", if liked { "heart_fill" } else { "heart" }, if liked { "Remove from Liked Songs" } else { "Add to Liked Songs" }, &pal, liked).mr(px(-12.)).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.toggle_like(cx))));

        let left = div()
            .flex_1()
            .min_w_0()
            .h_full()
            .flex()
            .flex_col()
            .items_center()
            .justify_center()
            .gap(space::XL)
            .child(
                div()
                    .size(px(art))
                    .flex_none()
                    .rounded(px(12.))
                    .overflow_hidden()
                    .bg(rgba(0xffffff14))
                    .shadow_lg()
                    .flex()
                    .items_center()
                    .justify_center()
                    .child(match cover {
                        Some(c) => img(c).size_full().rounded(px(12.)).object_fit(ObjectFit::Cover).into_any_element(),
                        None => icon("note", px(72.), pal.faint).into_any_element(),
                    }),
            )
            .child(info)
            .child(div().w(px(art)).child(self.progress(true, cx)))
            .child(div().w(px(art)).child(self.controls("np", cx)));

        let body = div()
            .flex_1()
            .min_h_0()
            .flex()
            .gap(px(pad))
            .px(px(pad))
            .pb(space::XXL)
            .child(left)
            .when(side, |d| d.child(self.np_side(side_w, cx)));

        let anim_id = self.np.anim;
        div()
            .id("now-playing")
            .absolute()
            .left_0()
            .w(vp.width)
            .h(vp.height)
            .occlude()
            .bg(rgb(0x121212))
            .child(bg)
            .child(
                div()
                    .relative()
                    .size_full()
                    .flex()
                    .flex_col()
                    .child(
                        div()
                            .h(px(72.))
                            .flex_none()
                            .flex()
                            .items_center()
                            .justify_between()
                            .px(px(pad - 12.))
                            .child(icon_button("np-close", "chevron_down", "Close (Esc)", &pal, false).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.set_np(false, cx))))
                            .child(
                                icon_button("np-fullscreen", if fs { "fullscreen_exit" } else { "fullscreen" }, if fs { "Exit full screen (Esc)" } else { "Full screen (F11)" }, &pal, false)
                                    .on_click(cx.listener(|this, _: &ClickEvent, w, cx| this.toggle_fullscreen(w, cx))),
                            ),
                    )
                    .child(body),
            )
            .with_animation(("np-slide", anim_id), Animation::new(NP_SLIDE).with_easing(ease_out_quint()), move |el, d| {
                let off = if open { 1.0 - d } else { d };
                el.top(px(vh * off)).opacity(if open { 0.6 + 0.4 * d } else { 1.0 - 0.4 * d })
            })
            .into_any_element()
    }

    fn np_side(&mut self, w: f32, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let tab = self.np.tab;
        let tab_btn = |id: &'static str, label: &'static str, active: bool| {
            div()
                .id(id)
                .h(size::TARGET)
                .px(space::L)
                .flex()
                .items_center()
                .rounded_full()
                .cursor_pointer()
                .font_weight(FontWeight::BOLD)
                .text_color(if active { rgb(0x121212) } else { pal.dim })
                .when(active, |d| d.bg(pal.fg))
                .when(!active, |d| d.hover(|s| s.bg(rgba(0xffffff14)).text_color(rgb(0xffffff))))
                .child(label)
        };
        let content: AnyElement = match tab {
            NpTab::UpNext => self.up_next(cx).into_any_element(),
            NpTab::Lyrics => self.lyrics_view().into_any_element(),
        };
        div()
            .w(px(w))
            .flex_none()
            .h_full()
            .flex()
            .flex_col()
            .gap(space::L)
            .p(space::L)
            .rounded(px(16.))
            .bg(rgba(0x0000004d))
            .border_1()
            .border_color(rgba(0xffffff14))
            .child(
                div()
                    .flex()
                    .gap(space::S)
                    .child(tab_btn("tab-next", "Up next", tab == NpTab::UpNext).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.set_tab(NpTab::UpNext, cx))))
                    .child(tab_btn("tab-lyrics", "Lyrics", tab == NpTab::Lyrics).on_click(cx.listener(|this, _: &ClickEvent, _, cx| this.set_tab(NpTab::Lyrics, cx)))),
            )
            .child(div().flex_1().min_h_0().child(content))
    }

    fn up_next(&mut self, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let cur = self.queue.position();
        let items: Vec<_> = self.queue.items().to_vec();
        let mut list = div().flex().flex_col().gap(px(2.));
        for (i, t) in items.iter().enumerate() {
            let c = self.cover(&t.art(120), 80, cx);
            let is_cur = Some(i) == cur;
            list = list.child(
                div()
                    .id(("q", i))
                    .h(px(56.))
                    .px(space::S)
                    .flex()
                    .items_center()
                    .gap(space::M)
                    .rounded(px(8.))
                    .cursor_pointer()
                    .when(is_cur, |d| d.bg(rgba(0xffffff1a)))
                    .hover(|s| s.bg(rgba(0xffffff14)))
                    .active(|s| s.bg(rgba(0xffffff24)))
                    .child(
                        div().size(px(40.)).flex_none().rounded(px(4.)).overflow_hidden().bg(pal.skeleton).child(match c {
                            Some(c) => img(c).size_full().rounded(px(4.)).object_fit(ObjectFit::Cover).into_any_element(),
                            None => div().into_any_element(),
                        }),
                    )
                    .child(
                        div()
                            .flex_1()
                            .min_w_0()
                            .flex()
                            .flex_col()
                            .child(div().font_weight(FontWeight::BOLD).text_color(if is_cur { pal.accent } else { pal.fg }).truncate().child(t.title.clone()))
                            .child(div().text_size(text::SMALL).text_color(pal.dim).truncate().child(t.artist.clone())),
                    )
                    .child(self.mono().flex_none().child(t.duration.clone()))
                    .on_click(cx.listener(move |this, _: &ClickEvent, _, cx| this.jump(i, cx))),
            );
        }
        if items.is_empty() {
            list = list.child(div().py(px(48.)).text_center().text_color(pal.dim).child("Nothing queued"));
        }
        div().id("queue-scroll").size_full().overflow_y_scroll().track_scroll(&self.queue_scroll).child(list)
    }

    fn lyrics_view(&self) -> impl IntoElement {
        let pal = self.pal;
        let empty = |msg: &'static str| {
            div().size_full().flex().flex_col().items_center().justify_center().gap(space::M).child(icon("lyrics", px(40.), pal.faint)).child(div().text_color(pal.dim).child(msg))
        };
        match &self.lyrics {
            None | Some((_, None)) => empty("Finding lyrics\u{2026}").into_any_element(),
            Some((_, Some(l))) if l.lines.is_empty() => empty("No lyrics for this song").into_any_element(),
            Some((_, Some(l))) => {
                let cur = self.lyrics_line;
                let mut col = div().flex().flex_col().gap(space::M).py(space::L);
                for (i, (_, line)) in l.lines.iter().enumerate() {
                    let (color, weight) = if !l.synced {
                        (pal.fg, FontWeight::MEDIUM)
                    } else if Some(i) == cur {
                        (pal.fg, FontWeight::BOLD)
                    } else if cur.is_some_and(|c| i < c) {
                        (rgba(0xffffff66), FontWeight::BOLD)
                    } else {
                        (rgba(0xffffff8c), FontWeight::BOLD)
                    };
                    col = col.child(div().text_size(if l.synced { px(20.) } else { text::BODY }).font_weight(weight).text_color(color).child(if line.is_empty() { "\u{266a}".to_string() } else { line.clone() }));
                }
                col = col.child(div().pt(space::L).text_size(text::CAPTION).text_color(pal.faint).child(format!("Lyrics from {}", l.source)));
                div().id("lyrics-scroll").size_full().overflow_y_scroll().track_scroll(&self.lyrics_scroll).child(col).into_any_element()
            }
        }
    }
}

impl Render for EmberApp {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let pal = self.pal;
        let glass = pal.kind == ThemeKind::Glass;
        let backdrop = self.backdrop.as_ref().map(|b| b.1.clone());
        let rail = self.rail(cx).into_any_element();
        let home = self.home(cx).into_any_element();
        let bar = self.player_bar(window, cx).into_any_element();
        let np = if self.np.visible { Some(self.now_playing(window, cx).into_any_element()) } else { None };
        let toast = self.toast.as_ref().map(|t| t.0.clone());
        div()
            .id("root")
            .key_context("Ember")
            .track_focus(&self.focus)
            .on_action(cx.listener(|this, _: &ToggleFullscreen, w, cx| this.toggle_fullscreen(w, cx)))
            .on_action(cx.listener(|this, _: &Escape, w, cx| {
                if this.fullscreen || w.is_fullscreen() {
                    this.toggle_fullscreen(w, cx);
                } else if this.np.open {
                    this.set_np(false, cx);
                }
            }))
            .on_action(cx.listener(|this, _: &PlayPause, _, cx| this.toggle_play(cx)))
            .on_action(cx.listener(|this, _: &NextTrack, _, cx| this.next(cx)))
            .on_action(cx.listener(|this, _: &PrevTrack, _, cx| this.prev(cx)))
            .on_action(cx.listener(|this, _: &ToggleNowPlaying, _, cx| {
                let o = !this.np.open;
                this.set_np(o, cx)
            }))
            .on_action(cx.listener(|this, _: &SeekForward, _, cx| {
                this.seek_by(5.0);
                cx.notify()
            }))
            .on_action(cx.listener(|this, _: &SeekBack, _, cx| {
                this.seek_by(-5.0);
                cx.notify()
            }))
            .on_action(cx.listener(|this, _: &VolumeUp, _, cx| {
                let v = this.engine.volume() + 0.05;
                this.set_volume(v);
                this.save_settings();
                cx.notify()
            }))
            .on_action(cx.listener(|this, _: &VolumeDown, _, cx| {
                let v = this.engine.volume() - 0.05;
                this.set_volume(v);
                this.save_settings();
                cx.notify()
            }))
            .on_action(cx.listener(|this, _: &ToggleTheme, _, cx| this.toggle_theme(cx)))
            .on_action(cx.listener(|this, _: &RefreshHome, _, cx| this.load_home(true, cx)))
            .on_action(cx.listener(|this, _: &Quit, _, cx| {
                this.save_queue();
                cx.quit()
            }))
            .on_mouse_down(MouseButton::Left, cx.listener(|this, _: &MouseDownEvent, w, cx| {
                // Keep keyboard shortcuts working after clicks anywhere.
                if !this.focus.is_focused(w) {
                    w.focus(&this.focus, cx);
                }
            }))
            .on_mouse_move(cx.listener(Self::on_drag_move))
            .on_mouse_up(MouseButton::Left, cx.listener(Self::on_drag_end))
            .on_mouse_up_out(MouseButton::Left, cx.listener(Self::on_drag_end))
            .size_full()
            .relative()
            .overflow_hidden()
            .font_family(text::UI_FONT)
            .font_weight(FontWeight::MEDIUM)
            .text_size(text::BODY)
            .line_height(relative(1.3))
            .text_color(pal.fg)
            .bg(if glass { rgb(0x0b0b0b) } else { pal.bg })
            .when(glass, |d| {
                d.child(
                    div()
                        .absolute()
                        .inset_0()
                        .when_some(backdrop, |d, b| d.child(img(b).size_full().object_fit(ObjectFit::Cover)))
                        .child(div().absolute().inset_0().bg(rgba(0x000000a6))),
                )
            })
            .child(
                div()
                    .relative()
                    .size_full()
                    .flex()
                    .child(rail)
                    .child(div().flex_1().min_w_0().h_full().flex().flex_col().child(div().flex_1().min_h_0().child(home)).child(bar)),
            )
            .children(np)
            .when_some(toast, |d, msg| {
                d.child(
                    div().absolute().left_0().right_0().bottom(size::BAR + space::L).flex().justify_center().child(
                        div().px(space::L).py(px(10.)).rounded_full().bg(rgb(0x2a2a2a)).border_1().border_color(rgb(0x3a3a3a)).shadow_lg().text_color(rgb(0xffffff)).child(msg),
                    ),
                )
            })
    }
}
