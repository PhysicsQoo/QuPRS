mod clock { pub use std::time::{Instant,Duration,SystemTime,UNIX_EPOCH}; }
// rust/quprs/build.rs
use std::env;
use std::fs;
use std::io::{Cursor, Read};
#[path = "src/ganak_distribution.rs"]
mod ganak_distribution;
// The distribution validator is also compiled as part of the build script.
// Build-time Ganak validation reuses solver_process.rs, but it must never
// enable runtime QuPRS verification profiling. Supply a no-op recorder only
// in this build-script crate, which has a different crate root than pathsum.
mod diagnostics {
    pub(crate) fn span(_stage: &'static str) -> Option<()> { None }
    pub(crate) fn child_spawned() {}
}
#[path = "src/solver_process.rs"]
mod solver_process;
use std::path::{Path, PathBuf};


fn capture_wheel_toolchain(root: &Path, cmake_cache: Option<&Path>) {
    let Some(dir) = env::var_os("QUPRS_BUILD_CAPTURE_DIR") else { return; };
    let dir = PathBuf::from(dir);
    // cibuildwheel copies the Linux project into its isolated container.
    // The existing /host mount carries only this run's evidence back out.
    let output_dir = if cfg!(target_os = "linux") && env::var_os("CIBUILDWHEEL").is_some() {
        Path::new("/host").join(dir.strip_prefix("/").expect("absolute capture path"))
    } else { dir };
    assert!(output_dir.is_dir(), "CI capture directory missing");
    let python = env::var("PYO3_PYTHON").or_else(|_| env::var("PYTHON_SYS_EXECUTABLE"))
        .unwrap_or_else(|_| "python3".into());
    let mut cmd = std::process::Command::new(python);
    cmd.arg(root.join("scripts/capture_release_toolchain.py"))
        .args(["snapshot", "--kind", "wheel", "--root"]).arg(root)
        .arg("--output").arg(output_dir.join("toolchain-environment.json"));
    if let Some(cache) = cmake_cache { cmd.arg("--cmake-cache").arg(cache); }
    assert!(cmd.status().expect("capture producer Python").success(), "wheel toolchain capture failed");
}

fn main() {
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    // Compilation features never select a verification method or solver
    // installation mode. Source checkout builds retain the existing pinned
    // solver provisioning; an extracted registry crate requires external
    // executables and never downloads or writes into a Python package.
    println!("cargo:rerun-if-env-changed=QUPRS_SOLVER_PROVISION");
    println!("cargo:rerun-if-env-changed=QUPRS_BUILD_CAPTURE_DIR");
    let repo_root = manifest_dir.parent().and_then(Path::parent);
    let is_source_checkout = repo_root.is_some_and(|root|
        root.join("src/QuPRS/__init__.py").is_file()
    );
    let mode = env::var("QUPRS_SOLVER_PROVISION").unwrap_or_else(|_| "auto".into());
    let provision = match mode.as_str() {
        "auto" => is_source_checkout,
        "source" if is_source_checkout => true,
        "source" => panic!("QUPRS_SOLVER_PROVISION=source requires a QuPRS source checkout"),
        "external" => false,
        _ => panic!("QUPRS_SOLVER_PROVISION must be auto, source or external"),
    };
    if env::var_os("CARGO_FEATURE_HIGH_PRECISION_GPMC").is_some() {
        // No additional Cargo crate or solver patch. Keep the native bridge
        // behind an opt-in feature until static wheel portability is proven.
        let output = PathBuf::from(env::var("OUT_DIR").unwrap());
        let input = manifest_dir.join("native/mpfr_weight_bridge.c");
        let obj = output.join("quprs_mpfr_bridge.o");
        let library = output.join("libquprs_phase_mpfr.a");
        let includes = pkg_config::probe_library("mpfr")
            .expect("The high-precision GPMC feature requires MPFR headers");
        // Homebrew stores GMP and MPFR in separate keg-only include dirs.
        // mpfr.h imports gmp.h; MPFR's own .pc include flags may omit GMP.
        let gmp_includes = pkg_config::probe_library("gmp")
            .expect("The high-precision GPMC feature requires GMP headers");
        let compiler = env::var("CC").unwrap_or_else(|_|"cc".to_string());
        let mut cc = std::process::Command::new(compiler);
        cc.args(["-std=c11","-O2","-fPIC","-c"]).arg(&input).arg("-o").arg(&obj);
        for path in includes.include_paths.iter().chain(gmp_includes.include_paths.iter()) {
            cc.arg(format!("-I{}",path.display()));
        }
        assert!(cc.status().expect("C compiler missing").success(),"MPFR C bridge build failed");
        let archiver = env::var("AR").unwrap_or_else(|_|"ar".to_string());
        assert!(std::process::Command::new(archiver).args(["rcs"])
            .arg(&library).arg(&obj).status().expect("archiver missing").success());
        println!("cargo:rustc-link-search=native={}",output.display());
        println!("cargo:rustc-link-lib=static=quprs_phase_mpfr");
        println!("cargo:rustc-link-lib=mpfr");
        println!("cargo:rustc-link-lib=gmp");
        println!("cargo:rerun-if-changed={}",input.display());
    }
    // External provisioning remains compatible with full RR/Hybrid/WMC:
    // only the solver executable discovery differs, not the verification API.
    if !provision {
        println!("cargo:rerun-if-changed=build.rs");
        return;
    }
    let target_os = env::var("CARGO_CFG_TARGET_OS").unwrap();
    let target_arch = env::var("CARGO_CFG_TARGET_ARCH").unwrap();

    // Define the target directory for the final binaries (corresponds to src/QuPRS/utils/wmc_tools)
    // Maturin will automatically package the src directory under the package root into the wheel
    let dest_tools_dir = manifest_dir
        .parent()
        .unwrap() // rust/
        .parent()
        .unwrap() // QuPRS/
        .join("src")
        .join("QuPRS")
        .join("utils")
        .join("wmc_tools");

    fs::create_dir_all(&dest_tools_dir).expect("Failed to create wmc_tools directory");

    // ==========================================
    // 1. Download and install Ganak
    // ==========================================
    let ganak_dest = dest_tools_dir.join(if target_os == "windows" {
        "ganak.exe"
    } else {
        "ganak"
    });
    
    println!("cargo:rerun-if-changed=../../src/QuPRS/utils/ganak-release.txt");
    println!("cargo:rerun-if-changed=src/ganak_distribution.rs");
    // Always hash cached bytes; mere file existence is not release identity.
    let valid = fs::read(&ganak_dest).ok()
        .and_then(|b| ganak_distribution::validate(&b, &target_os, &target_arch).ok());
    if valid.is_none() {
        download_and_extract_ganak(&target_os, &target_arch, &ganak_dest);
    }
    println!("cargo:warning=Ganak {} sha256={}", ganak_distribution::VERSION,
        ganak_distribution::validate(&fs::read(&ganak_dest).unwrap(), &target_os, &target_arch).unwrap());

    // Inject environment variable for Rust code to use during development/testing
    println!("cargo:rustc-env=GANAK_BIN_PATH={}", ganak_dest.display());
    println!("cargo:rerun-if-changed={}", ganak_dest.display());

    // The manylinux_2_28 wheel ABI is older than the Ubuntu 22.04 CLI's
    // glibc 2.35 floor. Compile the SAME pinned GPMC v1.0.2 source against
    // the manylinux native toolchain, never repackage newer ELF symbols.
    // This is an explicitly scoped wheel build, not the source default.
    println!("cargo:rerun-if-env-changed=QUPRS_GPMC_WHEEL_SOURCE");
    if let Ok(wheel_source) = env::var("QUPRS_GPMC_WHEEL_SOURCE") {
        assert_eq!(wheel_source, "1", "Unsupported GPMC wheel source-build mode");
        assert_eq!(target_os, "linux", "GPMC source-build mode is Linux wheel-only");
        let source = manifest_dir.parent().unwrap().join("target/gpmc-wheel-source");
        assert!(source.join("CMakeLists.txt").is_file(),
                "GPMC wheel source must be fetched and SHA-pinned first");
        let actual = std::process::Command::new("git").args(["rev-parse", "HEAD"])
            .current_dir(&source).output()
            .expect("git required for GPMC wheel source provenance");
        assert!(actual.status.success(), "GPMC wheel source git identity unavailable");
        assert_eq!(String::from_utf8(actual.stdout).unwrap().trim(),
                   "93cae8dbf2da967e34fea8b7f40bc8f98362e2e0",
                   "GPMC wheel source identity mismatch");
        let mut config = cmake::Config::new(&source);
        config.define("CMAKE_BUILD_TYPE", "Release")
              .define("CMAKE_CXX_STANDARD", "11");
        let built = config.build_target("all").build();
        let executable = [
            built.join("build/gpmc"), built.join("build/bin/gpmc"),
            built.join("build/Release/gpmc"),
        ].into_iter().find(|p| p.is_file())
            .expect("Pinned GPMC source build produced no executable");
        let target = dest_tools_dir.join("gpmc");
        fs::copy(&executable, &target).expect("Copy wheel-built GPMC into Python resources");
        println!("cargo:rustc-env=GPMC_BIN_PATH={}", target.display());
        println!("cargo:rerun-if-changed={}", source.join("CMakeLists.txt").display());
        println!("cargo:rerun-if-changed={}", target.display());
        println!("cargo:warning=GPMC manylinux native source build verified v1.0.2 source SHA");
        capture_wheel_toolchain(repo_root.unwrap(), Some(&built.join("build/CMakeCache.txt")));
        return;
    }

    // Source checkout default: use the exact SHA-256 pinned GPMC v1.0.2
    // executable, exactly like the independently pinned Ganak release.
    // Registry crates remain external and never fetch a solver.
    println!("cargo:rerun-if-env-changed=QUPRS_GPMC_RELEASE");
    let selected = env::var("QUPRS_GPMC_RELEASE")
        .unwrap_or_else(|_| "v1.0.2".to_string());
    assert_eq!(selected, "v1.0.2", "Unsupported GPMC release selection");
    let root = manifest_dir.parent().unwrap().parent().unwrap();
    let installer = root.join("scripts/install_gpmc_release.py");
    let pinned = root.join("src/QuPRS/utils/gpmc-release.txt");
    println!("cargo:rerun-if-changed={}", installer.display());
    println!("cargo:rerun-if-changed={}", pinned.display());
    let binary = dest_tools_dir.join(if target_os == "windows" { "gpmc.exe" } else { "gpmc" });
    let python = env::var("QUPRS_PYTHON_EXECUTABLE").unwrap_or_else(|_| {
        if cfg!(windows) { "python" } else { "python3" }.into()
    });
    println!("cargo:rerun-if-env-changed=QUPRS_PYTHON_EXECUTABLE");
    let status = std::process::Command::new(python)
        .arg(installer).arg("--dest").arg(&binary)
        .arg("--system").arg(&target_os).arg("--machine").arg(&target_arch)
        .status().expect("Python required for pinned GPMC release provisioning");
    assert!(status.success(), "Pinned GPMC release provisioning failed");
    capture_wheel_toolchain(root, None);
    println!("cargo:rustc-env=GPMC_BIN_PATH={}", binary.display());
    println!("cargo:rerun-if-changed={}", binary.display());
}

// Only transient network acquisition failures are retried. Checksum and
// architecture mismatches remain fail-closed; no alternate sources are used.
fn fetch_ganak_archive(url: &str) -> Vec<u8> {
    use std::time::Duration;
    let client = reqwest::blocking::Client::builder()
        .connect_timeout(Duration::from_secs(10))
        .timeout(Duration::from_secs(45))
        .build()
        .expect("Failed to create Ganak HTTP client");
    for attempt in 1u64..=3 {
        let result = client.get(url).send()
            .and_then(|response| response.error_for_status())
            .and_then(|response| response.bytes());
        match result {
            Ok(bytes) => return bytes.to_vec(),
            Err(error) => {
                let transient = error.status().is_some_and(|status| {
                    status.as_u16() == 429 || status.is_server_error()
                }) || error.is_timeout() || error.is_connect();
                if !transient || attempt == 3 {
                    panic!("Pinned Ganak download failed after {attempt} attempt(s): {error}");
                }
                let delay = Duration::from_secs(1 << (attempt - 1));
                eprintln!(
                    "Transient Ganak download failure ({attempt}/3): {error}; retrying in {}s",
                    delay.as_secs()
                );
                std::thread::sleep(delay);
            }
        }
    }
    unreachable!("Ganak download retries have a finite bound")
}

/// Verify the official archive before extracting only its executable.
fn download_and_extract_ganak(target_os: &str, target_arch: &str, dest_path: &Path) {
    let fields = ganak_distribution::asset(target_os, target_arch).unwrap_or_else(|e| panic!("{e}"));
    let filename = fields[2];
    let url = format!("https://github.com/meelgroup/ganak/releases/download/release/v{}/{}",
        ganak_distribution::VERSION, filename);
    // A content-verified archive cache also supports reproducible offline rebuilds.
    let cache = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap()).join("../target/ganak-release-cache").join(filename);
    let bytes = match fs::read(&cache) {
        Ok(b) if ganak_distribution::fingerprint(&b) == fields[3] => b,
        _ => {
            println!("cargo:warning=Downloading Ganak from {url}");
            let b = fetch_ganak_archive(&url);
            assert_eq!(ganak_distribution::fingerprint(&b), fields[3], "Ganak archive SHA256 mismatch");
            fs::create_dir_all(cache.parent().unwrap()).unwrap();
            fs::write(&cache, &b).unwrap();
            b
        }
    };
    assert_eq!(ganak_distribution::fingerprint(&bytes), fields[3], "Ganak archive SHA256 mismatch");
    let mut executable = Vec::new();
    if filename.ends_with(".zip") {
        let mut archive = zip::ZipArchive::new(Cursor::new(bytes)).expect("Invalid Ganak ZIP");
        for i in 0..archive.len() {
            let mut entry = archive.by_index(i).unwrap();
            if Path::new(entry.name()).file_name().and_then(|s| s.to_str()) == Some("ganak.exe") {
                entry.read_to_end(&mut executable).unwrap();
                break;
            }
        }
    } else {
        // Unix release archives have a root-level ganak executable. Use the
        // platform tar rather than add another archive implementation.
        let archive_path = dest_path.with_extension("tar.gz");
        fs::write(&archive_path, bytes).unwrap();
        let output = std::process::Command::new("tar")
            .args(["-xOzf"]).arg(&archive_path).arg("ganak").output()
            .expect("tar is required to extract the Ganak Unix release");
        let _ = fs::remove_file(archive_path);
        assert!(output.status.success(), "Ganak tar extraction failed: {}", String::from_utf8_lossy(&output.stderr));
        executable = output.stdout;
    }
    ganak_distribution::validate(&executable, target_os, target_arch).unwrap_or_else(|e| panic!("{e}"));
    let temporary = dest_path.with_extension("installing");
    fs::write(&temporary, &executable).unwrap();
    #[cfg(unix)] {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&temporary, fs::Permissions::from_mode(0o755)).unwrap();
    }
    // Windows cannot replace an existing file with rename.
    if dest_path.exists() { fs::remove_file(dest_path).unwrap(); }
    fs::rename(temporary, dest_path).unwrap();
}
