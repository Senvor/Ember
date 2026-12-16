//! Checks GitHub for a newer Ember 2 release on launch. When there is one the
//! rail shows an update button that opens the release page.
//! (Installing in place, like v1's updater, comes with the v2 packaging milestone.)

use serde::Deserialize;

#[derive(Deserialize)]
struct Release {
    tag_name: String,
    html_url: String,
    #[serde(default)]
    draft: bool,
}

/// "2.1.0" > "2.0.0-alpha.1"? Pre-release tags sort before their release.
pub fn newer(remote: &str, local: &str) -> bool {
    fn parts(v: &str) -> (Vec<u64>, Option<String>) {
        let v = v.trim_start_matches('v');
        let (core, pre) = match v.split_once('-') {
            Some((c, p)) => (c, Some(p.to_string())),
            None => (v, None),
        };
        (core.split('.').map(|x| x.parse().unwrap_or(0)).collect(), pre)
    }
    let (rc, rp) = parts(remote);
    let (lc, lp) = parts(local);
    if rc != lc {
        return rc > lc;
    }
    match (rp, lp) {
        (None, Some(_)) => true,
        (Some(r), Some(l)) => r > l,
        _ => false,
    }
}

/// (version, page url) of a newer v2 release, if any.
pub fn check(local: &str) -> Option<(String, String)> {
    let list: Vec<Release> = reqwest::blocking::Client::builder()
        .user_agent("Ember")
        .timeout(std::time::Duration::from_secs(10))
        .build()
        .ok()?
        .get("https://api.github.com/repos/Senvor/Ember/releases?per_page=20")
        .send()
        .ok()?
        .json()
        .ok()?;
    list.into_iter()
        .filter(|r| !r.draft && r.tag_name.trim_start_matches('v').starts_with('2'))
        .find(|r| newer(&r.tag_name, local))
        .map(|r| (r.tag_name, r.html_url))
}

#[cfg(test)]
mod tests {
    use super::newer;

    #[test]
    fn versions() {
        assert!(newer("v2.0.0", "2.0.0-alpha.1"));
        assert!(newer("v2.0.1", "2.0.0"));
        assert!(!newer("v2.0.0", "2.0.0"));
        assert!(!newer("v1.3.13", "2.0.0-alpha.1"));
        assert!(newer("v2.0.0-beta.1", "2.0.0-alpha.1"));
    }
}
