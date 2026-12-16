//! Album art: downloaded once, cached on disk, decoded for GPUI. Also the
//! blurred backdrop and the accent colour taken from the playing song's cover.

use std::collections::HashMap;
use std::io::Cursor;
use std::path::PathBuf;
use std::sync::Arc;

use gpui::{Image, ImageFormat, Rgba};
use image::{GenericImageView, imageops::FilterType};

pub enum Cover {
    Loading,
    Ready(Arc<Image>),
    Failed,
}

#[derive(Default)]
pub struct Covers {
    pub map: HashMap<String, Cover>,
}

fn cache_dir() -> PathBuf {
    ember_core::storage::path("covers")
}

fn cache_file(url: &str) -> PathBuf {
    cache_dir().join(format!("{:x}.img", md5::compute(url.as_bytes())))
}

/// The cover's bytes, from the disk cache or the internet.
pub fn fetch(url: &str) -> anyhow::Result<Vec<u8>> {
    let f = cache_file(url);
    if let Ok(b) = std::fs::read(&f) {
        if !b.is_empty() {
            return Ok(b);
        }
    }
    let b = reqwest::blocking::Client::builder()
        .timeout(std::time::Duration::from_secs(15))
        .user_agent("Ember")
        .build()?
        .get(url)
        .send()?
        .error_for_status()?
        .bytes()?
        .to_vec();
    let _ = std::fs::create_dir_all(cache_dir());
    let _ = std::fs::write(&f, &b);
    Ok(b)
}

/// Decode and square-crop (YouTube's hqdefault has black bars), re-encoded as PNG
/// at `size` px so GPUI uploads a small texture.
pub fn square(bytes: &[u8], size: u32) -> anyhow::Result<Arc<Image>> {
    let img = image::load_from_memory(bytes)?;
    let (w, h) = img.dimensions();
    // hqdefault.jpg is 480x360 with letterbox bars: take the centre square of the 16:9 frame.
    let side = if w * 3 == h * 4 { (h * 3 / 4).min(w) } else { w.min(h) };
    let x = (w - side) / 2;
    let y = (h - side) / 2;
    let sq = img.crop_imm(x, y, side, side).resize_exact(size, size, FilterType::Triangle);
    let mut out = Vec::new();
    sq.write_to(&mut Cursor::new(&mut out), image::ImageFormat::Png)?;
    Ok(Arc::new(Image::from_bytes(ImageFormat::Png, out)))
}

/// A heavily blurred, darkened copy for the Glass backdrop and Now Playing,
/// plus the cover's accent colour (vivid enough for white text on top).
pub fn backdrop(bytes: &[u8]) -> anyhow::Result<(Arc<Image>, Rgba)> {
    let img = image::load_from_memory(bytes)?;
    // Blur a tiny copy: cheap, and upscaling it adds more softness for free.
    let small = img.resize_exact(48, 48, FilterType::Triangle).blur(6.0);
    let big = image::DynamicImage::ImageRgba8(small.to_rgba8()).resize_exact(320, 200, FilterType::CatmullRom);
    let mut out = Vec::new();
    big.write_to(&mut Cursor::new(&mut out), image::ImageFormat::Png)?;
    Ok((Arc::new(Image::from_bytes(ImageFormat::Png, out)), accent(&img)))
}

/// The average colour of the cover, darkened until white text reads on it (4.5:1).
pub fn accent(img: &image::DynamicImage) -> Rgba {
    let s = img.resize_exact(16, 16, FilterType::Triangle).to_rgb8();
    let (mut r, mut g, mut b, mut n) = (0f32, 0f32, 0f32, 0f32);
    for p in s.pixels() {
        // favour saturated pixels so the colour isn't always grey
        let (pr, pg, pb) = (p[0] as f32, p[1] as f32, p[2] as f32);
        let sat = (pr.max(pg).max(pb) - pr.min(pg).min(pb)) / 255.0;
        let wgt = 0.2 + sat;
        r += pr * wgt;
        g += pg * wgt;
        b += pb * wgt;
        n += wgt;
    }
    let mut c = Rgba { r: r / n / 255.0, g: g / n / 255.0, b: b / n / 255.0, a: 1.0 };
    while contrast_white(c) < 4.5 && (c.r + c.g + c.b) > 0.05 {
        c = Rgba { r: c.r * 0.9, g: c.g * 0.9, b: c.b * 0.9, a: 1.0 };
    }
    c
}

fn lum(c: f32) -> f32 {
    if c <= 0.03928 { c / 12.92 } else { ((c + 0.055) / 1.055).powf(2.4) }
}

pub fn contrast_white(c: Rgba) -> f32 {
    let l = 0.2126 * lum(c.r) + 0.7152 * lum(c.g) + 0.0722 * lum(c.b);
    1.05 / (l + 0.05)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accent_is_readable() {
        let img = image::DynamicImage::ImageRgb8(image::RgbImage::from_pixel(8, 8, image::Rgb([250, 220, 120])));
        let c = accent(&img);
        assert!(contrast_white(c) >= 4.5);
    }

    #[test]
    fn crops_letterboxed_thumbnails_square() {
        let img = image::DynamicImage::ImageRgb8(image::RgbImage::new(480, 360));
        let mut b = Vec::new();
        img.write_to(&mut Cursor::new(&mut b), image::ImageFormat::Png).unwrap();
        let out = square(&b, 64).unwrap();
        let dec = image::load_from_memory(&out.bytes).unwrap();
        assert_eq!(dec.dimensions(), (64, 64));
    }
}
