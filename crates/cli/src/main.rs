//! Native command-line interface for uAtlasGen.
//!
//! The CLI is a thin layer over `uatlasgen-core`: argument parsing, a JSON
//! report envelope, and the human-readable summary live here, while packing and
//! manifest generation stay in the core crate.

use std::path::PathBuf;
use std::process::ExitCode;

use clap::{Args, Parser, Subcommand, ValueEnum};
use serde::Serialize;
use uatlasgen_core::{
    build_atlas_from_components, compose_atlas, create_component_map, discover_images,
    export_manifest, extract_atlas, parse_size, read_manifest, render_preview, write_atlas,
    write_component_map, BuildOptions, ComponentAtlasOptions, ComponentMode, CoreError,
    CreateOptions, Flip, ManifestKind, EXPORT_FORMATS,
};

#[derive(Debug, Parser)]
#[command(
    name = "uatlasgen",
    version,
    about = "Universal Atlas Texture Generator",
    disable_help_subcommand = true
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Debug, Subcommand)]
enum Command {
    /// Detect components, write a color map and its component manifest
    Create(CreateArgs),
    /// Pack images into a texture atlas and write its JSON manifest
    Collage(CollageArgs),
    /// Pack the components of a color map into a texture atlas
    AtlasFromComponents(AtlasFromComponentsArgs),
    /// Validate manifests against the bundled JSON Schemas
    Validate(ValidateArgs),
    /// Extract atlas elements as PNG files
    Crop(CropArgs),
    /// Render an annotated preview of an atlas
    Preview(PreviewArgs),
    /// Export atlas metadata for game engines
    Export(ExportArgs),
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum ModeValue {
    Connected,
    EdgeTrim,
}

impl From<ModeValue> for ComponentMode {
    fn from(value: ModeValue) -> Self {
        match value {
            ModeValue::Connected => Self::Connected,
            ModeValue::EdgeTrim => Self::EdgeTrim,
        }
    }
}

#[derive(Debug, Args)]
struct CreateArgs {
    /// Source image (PNG recommended)
    input: PathBuf,
    /// Output color-map image
    output: PathBuf,
    /// Output JSON manifest (default: output filename with .json extension)
    #[arg(short = 'm', long = "manifest", value_name = "MANIFEST")]
    manifest: Option<PathBuf>,
    /// Alpha values at or below this value are transparent
    #[arg(long = "threshold", value_name = "0-255", default_value_t = 0)]
    threshold: i64,
    /// Pixel connectivity: 4 or 8
    #[arg(long = "connectivity", value_parser = ["4", "8"], default_value = "8")]
    connectivity: String,
    /// Element identification mode
    #[arg(long = "mode", value_enum, default_value = "connected")]
    mode: ModeValue,
    /// Border pixels removed from each element in edge-trim mode
    #[arg(long = "edge-trim", value_name = "PIXELS", default_value_t = 1)]
    edge_trim: i64,
    /// Optional RGB hex background color, for example 202020
    #[arg(long = "background", value_name = "RRGGBB")]
    background: Option<String>,
    /// Accepted for compatibility; this build is always fast
    #[arg(long = "no-fast")]
    no_fast: bool,
    /// Emit a machine-readable JSON report on stdout
    #[arg(long = "json")]
    json: bool,
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum Direction {
    #[value(name = "0", alias = "left-to-right")]
    LeftToRight,
    #[value(name = "1", alias = "right-to-left")]
    RightToLeft,
    #[value(name = "2", alias = "top-to-bottom")]
    TopToBottom,
    #[value(name = "3", alias = "bottom-to-top")]
    BottomToTop,
}

impl Direction {
    fn index(self) -> u8 {
        match self {
            Self::LeftToRight => 0,
            Self::RightToLeft => 1,
            Self::TopToBottom => 2,
            Self::BottomToTop => 3,
        }
    }
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum Rotation {
    #[value(name = "0")]
    Deg0,
    #[value(name = "90")]
    Deg90,
    #[value(name = "180")]
    Deg180,
    #[value(name = "270")]
    Deg270,
}

impl Rotation {
    fn degrees(self) -> u16 {
        match self {
            Self::Deg0 => 0,
            Self::Deg90 => 90,
            Self::Deg180 => 180,
            Self::Deg270 => 270,
        }
    }
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum FlipValue {
    None,
    Horizontal,
    Vertical,
    Both,
}

impl From<FlipValue> for Flip {
    fn from(value: FlipValue) -> Self {
        match value {
            FlipValue::None => Self::None,
            FlipValue::Horizontal => Self::Horizontal,
            FlipValue::Vertical => Self::Vertical,
            FlipValue::Both => Self::Both,
        }
    }
}

/// Layout options shared by `collage` and `atlas-from-components`.
#[derive(Debug, Args)]
struct PackingArgs {
    /// Output atlas PNG path
    #[arg(
        short = 'o',
        long = "output-atlas",
        value_name = "ATLAS",
        required = true
    )]
    output_atlas: PathBuf,
    /// Packing preference
    #[arg(
        short = 'f',
        long = "filling-position",
        value_enum,
        default_value = "left-to-right"
    )]
    filling_position: Direction,
    /// Spacing reserved around packed images
    #[arg(short = 'p', long = "padding", default_value_t = 0)]
    padding: u32,
    /// Replicate edge pixels into reserved padding
    #[arg(short = 'e', long = "extrude", default_value_t = 0)]
    extrude: u32,
    /// Allow automatic 90-degree clockwise rotation while packing
    #[arg(short = 'a', long = "allow-rotation")]
    allow_rotation: bool,
    /// Force a clockwise rotation before packing
    #[arg(long = "rotate", value_enum, default_value = "0")]
    rotate: Rotation,
    /// Flip images before packing
    #[arg(long = "flip", value_enum, default_value = "none")]
    flip: FlipValue,
    /// Trim transparent borders from each input image
    #[arg(short = 't', long = "trim")]
    trim: bool,
    /// Alpha values at or below this value are trimmed
    #[arg(long = "trim-threshold", value_name = "0-255", default_value_t = 0)]
    trim_threshold: u8,
    /// Round the output atlas dimensions up to powers of two
    #[arg(long = "pot")]
    pot: bool,
    /// Maximum atlas dimensions as WIDTHxHEIGHT
    #[arg(short = 's', long = "size", value_name = "WIDTHxHEIGHT")]
    size: Option<String>,
}

impl PackingArgs {
    fn options(&self, jobs: usize) -> Result<BuildOptions, CoreError> {
        Ok(BuildOptions {
            padding: self.padding,
            allow_rotation: self.allow_rotation,
            filling_position: self.filling_position.index(),
            size: match self.size.as_deref() {
                Some(value) => Some(parse_size(value)?),
                None => None,
            },
            extrude: self.extrude,
            trim: self.trim,
            trim_threshold: self.trim_threshold,
            rotate: self.rotate.degrees(),
            flip: self.flip.into(),
            pot: self.pot,
            jobs,
            preserve_names: false,
            names: None,
        })
    }

    fn validate(&self) -> Result<(), &'static str> {
        if self.extrude > self.padding {
            return Err("--extrude must be between zero and --padding");
        }
        Ok(())
    }
}

#[derive(Debug, Args)]
struct CollageArgs {
    /// Input image paths (PNG, JPEG, JPEG XL, WebP, TGA, BMP, TIFF, GIF)
    #[arg(
        short = 'i',
        long = "images",
        value_name = "IMAGE",
        num_args = 1..,
        conflicts_with = "directory",
        required_unless_present = "directory"
    )]
    images: Option<Vec<PathBuf>>,
    /// Directory from which input images are collected
    #[arg(short = 'd', long = "directory", value_name = "DIRECTORY")]
    directory: Option<PathBuf>,
    /// Include images in nested directories (requires --directory)
    #[arg(short = 'r', long = "recursive")]
    recursive: bool,
    #[command(flatten)]
    packing: PackingArgs,
    /// Parallel image decoding workers; 0 uses the CPU count
    #[arg(short = 'j', long = "jobs", default_value_t = 1)]
    jobs: usize,
    /// Preserve input paths in the manifest source field instead of basenames
    #[arg(long = "preserve-names")]
    preserve_names: bool,
    /// Emit a machine-readable JSON report on stdout
    #[arg(long = "json")]
    json: bool,
}

#[derive(Debug, Args)]
struct AtlasFromComponentsArgs {
    /// Color map produced by 'uatlasgen create'
    color_map: PathBuf,
    /// Component manifest (defaults to the color map path with a .json extension)
    #[arg(short = 'm', long = "manifest", value_name = "MANIFEST")]
    manifest: Option<PathBuf>,
    #[command(flatten)]
    packing: PackingArgs,
    /// Emit a machine-readable JSON report on stdout
    #[arg(long = "json")]
    json: bool,
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum KindValue {
    Atlas,
    Component,
}

impl From<KindValue> for ManifestKind {
    fn from(value: KindValue) -> Self {
        match value {
            KindValue::Atlas => Self::Atlas,
            KindValue::Component => Self::Component,
        }
    }
}

#[derive(Debug, Args)]
struct ValidateArgs {
    /// Manifest file(s) to validate
    #[arg(value_name = "MANIFEST", num_args = 1.., required = true)]
    manifests: Vec<PathBuf>,
    /// Expected manifest kind; detected from format when omitted
    #[arg(short = 'k', long = "kind", value_enum)]
    kind: Option<KindValue>,
    /// Emit a machine-readable JSON report on stdout
    #[arg(long = "json")]
    json: bool,
}

#[derive(Debug, Args)]
struct CropArgs {
    /// Input atlas image
    atlas: PathBuf,
    /// Atlas manifest (defaults to the atlas path with a .json extension)
    #[arg(short = 'm', long = "manifest", value_name = "MANIFEST")]
    manifest: Option<PathBuf>,
    /// Directory for extracted PNG files
    #[arg(
        short = 'o',
        long = "output-dir",
        value_name = "DIRECTORY",
        default_value = "cropped"
    )]
    output_dir: PathBuf,
    /// Restore original source dimensions for trimmed elements
    #[arg(long = "restore-size")]
    restore_size: bool,
    /// Emit a machine-readable JSON report on stdout
    #[arg(long = "json")]
    json: bool,
}

#[derive(Debug, Args)]
struct PreviewArgs {
    /// Input atlas image
    atlas: PathBuf,
    /// Atlas manifest (defaults to the atlas path with a .json extension)
    #[arg(short = 'm', long = "manifest", value_name = "MANIFEST")]
    manifest: Option<PathBuf>,
    /// Output preview PNG path (default: ATLAS.preview.png)
    #[arg(short = 'o', long = "output", value_name = "PNG")]
    output: Option<PathBuf>,
    /// Hide element labels
    #[arg(long = "no-labels")]
    no_labels: bool,
    /// Emit a machine-readable JSON report on stdout
    #[arg(long = "json")]
    json: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
enum ExportFormat {
    Texturepacker,
    Godot,
    Libgdx,
    Unity,
    All,
}

impl ExportFormat {
    fn name(self) -> &'static str {
        match self {
            Self::Texturepacker => "texturepacker",
            Self::Godot => "godot",
            Self::Libgdx => "libgdx",
            Self::Unity => "unity",
            Self::All => "all",
        }
    }
}

#[derive(Debug, Args)]
struct ExportArgs {
    /// uAtlasGen atlas manifest
    manifest: PathBuf,
    /// Export format(s); use 'all' for every format
    #[arg(
        short = 'f',
        long = "format",
        value_enum,
        num_args = 1..,
        default_value = "texturepacker"
    )]
    formats: Vec<ExportFormat>,
    /// Directory for exported metadata
    #[arg(
        short = 'o',
        long = "output-dir",
        value_name = "DIRECTORY",
        default_value = "exports"
    )]
    output_dir: PathBuf,
    /// Emit a machine-readable JSON report on stdout
    #[arg(long = "json")]
    json: bool,
}

#[derive(Debug, Serialize)]
struct CreateReport {
    command: &'static str,
    ok: bool,
    components: usize,
    width: u32,
    height: u32,
    color_map: String,
    manifest: String,
}

#[derive(Debug, Serialize)]
struct AtlasReport {
    command: &'static str,
    ok: bool,
    count: usize,
    width: u32,
    height: u32,
    atlas: String,
    manifest: String,
}

#[derive(Debug, Serialize)]
struct CropReport {
    command: &'static str,
    ok: bool,
    count: usize,
    output_dir: String,
}

#[derive(Debug, Serialize)]
struct PreviewReport {
    command: &'static str,
    ok: bool,
    preview: String,
}

#[derive(Debug, Serialize)]
struct ExportReport {
    command: &'static str,
    ok: bool,
    count: usize,
    output_dir: String,
    files: Vec<String>,
}

#[derive(Debug, Serialize)]
struct ValidateEntry {
    path: String,
    ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    error: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    format: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    version: Option<String>,
}

#[derive(Debug, Serialize)]
struct ValidateReport {
    command: &'static str,
    ok: bool,
    results: Vec<ValidateEntry>,
}

/// Failure envelope; field order is stable for scripts.
#[derive(Debug, Serialize)]
struct FailureReport<'a> {
    command: &'static str,
    ok: bool,
    error: &'a str,
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    match cli.command {
        Command::Create(args) => run_create(args),
        Command::Collage(args) => run_collage(args),
        Command::AtlasFromComponents(args) => run_atlas_from_components(args),
        Command::Validate(args) => run_validate(args),
        Command::Crop(args) => run_crop(args),
        Command::Preview(args) => run_preview(args),
        Command::Export(args) => run_export(args),
    }
}

fn usage_error(message: &str) -> ExitCode {
    eprintln!("usage error: {message}");
    ExitCode::from(2)
}

/// Report a failure: JSON reports exit `1`, text reports keep the usage-error
/// status `2`.
fn emit_failure(command: &'static str, as_json: bool, message: &str) -> ExitCode {
    if as_json {
        let payload = FailureReport {
            command,
            ok: false,
            error: message,
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&payload).expect("failure report is serializable")
        );
        ExitCode::from(1)
    } else {
        eprintln!("error: {message}");
        ExitCode::from(2)
    }
}

fn run_create(args: CreateArgs) -> ExitCode {
    let threshold = match u8::try_from(args.threshold) {
        Ok(value) => value,
        Err(_) => return emit_failure("create", args.json, "threshold must be between 0 and 255"),
    };
    if args.edge_trim < 0 {
        return emit_failure("create", args.json, "edge_trim must be zero or greater");
    }

    let options = CreateOptions {
        threshold,
        // Constrained to "4" or "8" by clap's value parser.
        connectivity: args
            .connectivity
            .parse()
            .expect("connectivity is validated by clap"),
        background: args.background.clone(),
        mode: args.mode.into(),
        edge_trim: args.edge_trim as u32,
    };
    let mut result = match create_component_map(&args.input, &options) {
        Ok(result) => result,
        Err(error) => return emit_failure("create", args.json, &error.to_string()),
    };
    let manifest_path =
        match write_component_map(&mut result, &args.output, args.manifest.as_deref()) {
            Ok(path) => path,
            Err(error) => {
                return emit_failure(
                    "create",
                    args.json,
                    &format!("could not write output: {error}"),
                );
            }
        };

    if args.json {
        let report = CreateReport {
            command: "create",
            ok: true,
            components: result.count(),
            width: result.width(),
            height: result.height(),
            color_map: args.output.to_string_lossy().into_owned(),
            manifest: manifest_path.to_string_lossy().into_owned(),
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&report).expect("report is serializable")
        );
        return ExitCode::SUCCESS;
    }

    println!(
        "Detected {} component(s) in {}x{} image.",
        result.count(),
        result.width(),
        result.height()
    );
    println!("Color map: {}", args.output.display());
    println!("Manifest:  {}", manifest_path.display());
    ExitCode::SUCCESS
}

fn jobs_value(jobs: usize) -> usize {
    if jobs == 0 {
        std::thread::available_parallelism()
            .map(|value| value.get())
            .unwrap_or(1)
    } else {
        jobs
    }
}

fn run_collage(args: CollageArgs) -> ExitCode {
    if let Err(message) = args.packing.validate() {
        return usage_error(message);
    }
    if args.recursive && args.directory.is_none() {
        return usage_error("--recursive requires --directory");
    }

    let outcome = (|| {
        let mut options = args.packing.options(jobs_value(args.jobs))?;
        options.preserve_names = args.preserve_names;
        let paths = discover_images(
            args.images.as_deref(),
            args.directory.as_deref(),
            args.recursive,
        )?;
        if args.preserve_names {
            let names = paths
                .iter()
                .map(|path| {
                    if let Some(root) = args.directory.as_deref() {
                        if let Ok(relative) = path.strip_prefix(root) {
                            let normalized = relative.to_string_lossy().replace('\\', "/");
                            if !normalized.is_empty() {
                                return normalized;
                            }
                        }
                    }
                    path.to_string_lossy().replace('\\', "/")
                })
                .collect();
            options.names = Some(names);
        }
        compose_atlas(&paths, &args.packing.output_atlas, &options)
    })();

    let result = match outcome {
        Ok(result) => result,
        Err(error) => {
            return emit_failure(
                "collage",
                args.json,
                &format!("could not create atlas: {error}"),
            );
        }
    };

    if args.json {
        let report = AtlasReport {
            command: "collage",
            ok: true,
            count: result.count,
            width: result.width,
            height: result.height,
            atlas: args.packing.output_atlas.to_string_lossy().into_owned(),
            manifest: result.manifest_path.to_string_lossy().into_owned(),
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&report).expect("report is serializable")
        );
        return ExitCode::SUCCESS;
    }

    println!(
        "Packed {} image(s) into {}x{} atlas.",
        result.count, result.width, result.height
    );
    println!("Atlas:    {}", args.packing.output_atlas.display());
    println!("Manifest: {}", result.manifest_path.display());
    ExitCode::SUCCESS
}

fn run_atlas_from_components(args: AtlasFromComponentsArgs) -> ExitCode {
    if let Err(message) = args.packing.validate() {
        return usage_error(message);
    }
    let atlas_name = args
        .packing
        .output_atlas
        .file_name()
        .map(|name| name.to_string_lossy().into_owned())
        .unwrap_or_else(|| "atlas.png".to_string());

    let outcome = (|| {
        let options = ComponentAtlasOptions {
            manifest: args.manifest.as_deref(),
            atlas_name: &atlas_name,
            build: args.packing.options(1)?,
        };
        let built = build_atlas_from_components(&args.color_map, &options)?;
        let manifest_path = write_atlas(&built, &args.packing.output_atlas)?;
        Ok::<_, CoreError>((built, manifest_path))
    })();

    let (built, manifest_path) = match outcome {
        Ok(value) => value,
        Err(error) => {
            return emit_failure(
                "atlas-from-components",
                args.json,
                &format!("could not build atlas from components: {error}"),
            );
        }
    };

    if args.json {
        let report = AtlasReport {
            command: "atlas-from-components",
            ok: true,
            count: built.manifest.elements.len(),
            width: built.image.width(),
            height: built.image.height(),
            atlas: args.packing.output_atlas.to_string_lossy().into_owned(),
            manifest: manifest_path.to_string_lossy().into_owned(),
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&report).expect("report is serializable")
        );
        return ExitCode::SUCCESS;
    }

    println!(
        "Packed {} component(s) into {}x{} atlas.",
        built.manifest.elements.len(),
        built.image.width(),
        built.image.height()
    );
    println!("Atlas:    {}", args.packing.output_atlas.display());
    println!("Manifest: {}", manifest_path.display());
    ExitCode::SUCCESS
}

fn run_validate(args: ValidateArgs) -> ExitCode {
    let kind = args.kind.map(ManifestKind::from);
    let mut failed = false;
    let mut results = Vec::with_capacity(args.manifests.len());
    for path in &args.manifests {
        let display = path.to_string_lossy().into_owned();
        match read_manifest(path, kind) {
            Ok(manifest) => {
                let field = |name: &str| {
                    manifest
                        .get(name)
                        .and_then(|value| value.as_str())
                        .map(str::to_string)
                };
                let format = field("format");
                let version = field("version");
                if !args.json {
                    println!(
                        "OK: {} ({} version {})",
                        path.display(),
                        format.clone().unwrap_or_else(|| "None".to_string()),
                        version.clone().unwrap_or_else(|| "None".to_string())
                    );
                }
                results.push(ValidateEntry {
                    path: display,
                    ok: true,
                    error: None,
                    format,
                    version,
                });
            }
            Err(error) => {
                failed = true;
                let message = error.to_string();
                if !args.json {
                    eprintln!("FAIL: {}: {message}", path.display());
                }
                results.push(ValidateEntry {
                    path: display,
                    ok: false,
                    error: Some(message),
                    format: None,
                    version: None,
                });
            }
        }
    }

    if args.json {
        let report = ValidateReport {
            command: "validate",
            ok: !failed,
            results,
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&report).expect("report is serializable")
        );
    }
    if failed {
        ExitCode::from(1)
    } else {
        ExitCode::SUCCESS
    }
}

fn run_crop(args: CropArgs) -> ExitCode {
    let manifest = args
        .manifest
        .clone()
        .unwrap_or_else(|| args.atlas.with_extension("json"));
    let files = match extract_atlas(&args.atlas, &manifest, &args.output_dir, args.restore_size) {
        Ok(files) => files,
        Err(error) => {
            return emit_failure(
                "crop",
                args.json,
                &format!("could not extract atlas: {error}"),
            );
        }
    };

    if args.json {
        let report = CropReport {
            command: "crop",
            ok: true,
            count: files.len(),
            output_dir: args.output_dir.to_string_lossy().into_owned(),
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&report).expect("report is serializable")
        );
        return ExitCode::SUCCESS;
    }

    println!(
        "Extracted {} image(s) to {}.",
        files.len(),
        args.output_dir.display()
    );
    ExitCode::SUCCESS
}

fn run_preview(args: PreviewArgs) -> ExitCode {
    let manifest = args
        .manifest
        .clone()
        .unwrap_or_else(|| args.atlas.with_extension("json"));
    let output = args.output.clone().unwrap_or_else(|| {
        let stem = args
            .atlas
            .file_stem()
            .map(|value| value.to_string_lossy().into_owned())
            .unwrap_or_else(|| "atlas".to_string());
        args.atlas.with_file_name(format!("{stem}.preview.png"))
    });
    let preview = match render_preview(&args.atlas, &manifest, &output, !args.no_labels) {
        Ok(path) => path,
        Err(error) => {
            return emit_failure(
                "preview",
                args.json,
                &format!("could not render atlas preview: {error}"),
            );
        }
    };

    if args.json {
        let report = PreviewReport {
            command: "preview",
            ok: true,
            preview: preview.to_string_lossy().into_owned(),
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&report).expect("report is serializable")
        );
        return ExitCode::SUCCESS;
    }

    println!("Preview: {}", preview.display());
    ExitCode::SUCCESS
}

fn run_export(args: ExportArgs) -> ExitCode {
    let formats: Vec<String> = if args.formats.contains(&ExportFormat::All) {
        EXPORT_FORMATS.iter().map(|name| name.to_string()).collect()
    } else {
        args.formats
            .iter()
            .map(|format| format.name().to_string())
            .collect()
    };
    let files = match export_manifest(&args.manifest, &formats, &args.output_dir) {
        Ok(files) => files,
        Err(error) => {
            return emit_failure(
                "export",
                args.json,
                &format!("could not export atlas metadata: {error}"),
            );
        }
    };

    if args.json {
        let report = ExportReport {
            command: "export",
            ok: true,
            count: files.len(),
            output_dir: args.output_dir.to_string_lossy().into_owned(),
            files: files
                .iter()
                .map(|path| path.to_string_lossy().into_owned())
                .collect(),
        };
        println!(
            "{}",
            serde_json::to_string_pretty(&report).expect("report is serializable")
        );
        return ExitCode::SUCCESS;
    }

    println!(
        "Exported {} metadata file(s) to {}.",
        files.len(),
        args.output_dir.display()
    );
    for path in &files {
        println!("  {}", path.display());
    }
    ExitCode::SUCCESS
}
