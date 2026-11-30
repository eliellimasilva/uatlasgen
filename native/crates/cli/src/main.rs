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
    compose_atlas, create_component_map, discover_images, parse_size, write_component_map,
    BuildOptions, ComponentMode, CreateOptions, Flip,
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
    /// Accepted for parity with the Python CLI; this build is always fast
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
    /// Parallel image decoding workers; 0 uses the CPU count
    #[arg(short = 'j', long = "jobs", default_value_t = 1)]
    jobs: usize,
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
struct CollageReport {
    command: &'static str,
    ok: bool,
    count: usize,
    width: u32,
    height: u32,
    atlas: String,
    manifest: String,
}

/// Failure envelope; field order matches the Python CLI report.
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
    }
}

fn usage_error(message: &str) -> ExitCode {
    eprintln!("usage error: {message}");
    ExitCode::from(2)
}

/// Report a failure, matching the Python CLI: JSON reports exit `1`, text
/// reports exit `2` because `argparse` treats them as errors.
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

fn run_collage(args: CollageArgs) -> ExitCode {
    if args.extrude > args.padding {
        return usage_error("--extrude must be between zero and --padding");
    }
    if args.recursive && args.directory.is_none() {
        return usage_error("--recursive requires --directory");
    }

    let outcome = (|| {
        let size = match args.size.as_deref() {
            Some(value) => Some(parse_size(value)?),
            None => None,
        };
        let paths = discover_images(
            args.images.as_deref(),
            args.directory.as_deref(),
            args.recursive,
        )?;
        let options = BuildOptions {
            padding: args.padding,
            allow_rotation: args.allow_rotation,
            filling_position: args.filling_position.index(),
            size,
            extrude: args.extrude,
            trim: args.trim,
            trim_threshold: args.trim_threshold,
            rotate: args.rotate.degrees(),
            flip: args.flip.into(),
            pot: args.pot,
            jobs: if args.jobs == 0 {
                std::thread::available_parallelism()
                    .map(|value| value.get())
                    .unwrap_or(1)
            } else {
                args.jobs
            },
        };
        compose_atlas(&paths, &args.output_atlas, &options)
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
        let report = CollageReport {
            command: "collage",
            ok: true,
            count: result.count,
            width: result.width,
            height: result.height,
            atlas: args.output_atlas.to_string_lossy().into_owned(),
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
    println!("Atlas:    {}", args.output_atlas.display());
    println!("Manifest: {}", result.manifest_path.display());
    ExitCode::SUCCESS
}
