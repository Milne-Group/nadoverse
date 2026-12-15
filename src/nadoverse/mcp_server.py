"""
Stdio or loopback Streamable HTTP MCP server for the *Nado toolkit.

Each tool imports its library lazily so the server starts even when only a
subset of extras are installed. Missing packages produce a clear install hint.

Use `nado mcp-config` to generate a client configuration.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal, Optional

from nadoverse.registry import install_command, tool_status

try:
    from fastmcp import FastMCP
except ImportError:
    raise ImportError(f"Run: {install_command('mcp')}")

mcp = FastMCP(
    name="nadoverse",
    instructions=(
        "Bioinformatics tools from the Milne group: genomics pipelines, "
        "signal quantification, genomic visualisation, track hub generation, "
        "Micro-Capture-C analysis, and sequence-to-function model training. "
        "Call list_nado_tools first to confirm which extras are installed. "
        "Use absolute paths on the server's filesystem, not the client's. "
        "Use the cluster scheduler for long or resource-intensive work."
    ),
)


def _install_hint(pypi_name: str, extra: str) -> str:
    return f"{pypi_name} is not installed. Run: {install_command(extra)}"


def _run(cmd: list[str]) -> str:
    """Run a CLI command, return stdout, raise RuntimeError on non-zero exit."""
    result = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"Command failed: {' '.join(cmd)}")
    return result.stdout.strip()


def _require_cli(command: str, pypi_name: str, extra: str) -> None:
    """Raise a clear install hint when a required CLI command is unavailable."""
    if shutil.which(command) is None:
        raise RuntimeError(_install_hint(pypi_name, extra))


# ─── BamNado helpers ─────────────────────────────────────────────────────────
#
# Targets the bamnado 0.9 CLI. Every command that reads BAMs shares the same
# read-filter flags, and both coverage commands share the same coverage flags,
# so the MCP tools take those as keyword arguments and pass them through here.

BamStrand = Literal["both", "forward", "reverse"]
BamNormalize = Literal["raw", "cpm", "rpkm"]
BamNormMethod = Literal["tmm", "csaw-background", "cpm", "median-of-ratios", "spike-in"]

_READ_FILTER_KEYS = (
    "strand", "proper_pairs", "min_mapq", "min_length", "max_length",
    "min_fragment_len", "max_fragment_len", "blacklist", "barcode_allowlist",
    "read_group", "tag", "tag_value", "ignore_duplicates", "ignore_secondary",
    "ignore_supplementary",
)
_COVERAGE_KEYS = (
    "bin_size", "normalize", "scale_factor", "fragment_counts", "shift",
    "truncate", "ignore_scaffolds", "threads",
)


def _pick(values: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: values[key] for key in keys}


def _add_read_filter_args(
    args: list[str],
    *,
    strand: str = "both",
    proper_pairs: bool = False,
    min_mapq: int = 20,
    min_length: int = 20,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcode_allowlist: Optional[str] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
    ignore_duplicates: bool = False,
    ignore_secondary: bool = False,
    ignore_supplementary: bool = False,
) -> None:
    if tag_value and not tag:
        raise ValueError("tag_value requires tag.")
    args += [
        "--strand", strand,
        "--min-mapq", str(min_mapq),
        "--min-length", str(min_length),
        "--max-length", str(max_length),
    ]
    if proper_pairs:
        args.append("--proper-pairs")
    if min_fragment_len is not None:
        args += ["--min-fragment-len", str(min_fragment_len)]
    if max_fragment_len is not None:
        args += ["--max-fragment-len", str(max_fragment_len)]
    if blacklist:
        args += ["--blacklist", blacklist]
    if barcode_allowlist:
        args += ["--barcode-allowlist", barcode_allowlist]
    if read_group:
        args += ["--read-group", read_group]
    if tag:
        args += ["--tag", tag]
    if tag_value:
        args += ["--tag-value", tag_value]
    if ignore_duplicates:
        args.append("--ignore-duplicates")
    if ignore_secondary:
        args.append("--ignore-secondary")
    if ignore_supplementary:
        args.append("--ignore-supplementary")


def _add_coverage_args(
    args: list[str],
    *,
    bin_size: Optional[int] = 50,
    normalize: str = "raw",
    scale_factor: Optional[float] = None,
    fragment_counts: bool = False,
    shift: str = "0,0,0,0",
    truncate: Optional[str] = None,
    ignore_scaffolds: bool = False,
    threads: int = 6,
) -> None:
    args += ["--normalize", normalize, "--threads", str(threads)]
    if bin_size is not None:
        args += ["--bin-size", str(bin_size)]
    if scale_factor is not None:
        args += ["--scale-factor", str(scale_factor)]
    if fragment_counts:
        args.append("--fragment-counts")
    if shift != "0,0,0,0":
        args += ["--shift", shift]
    if truncate:
        args += ["--truncate", truncate]
    if ignore_scaffolds:
        args.append("--ignore-scaffolds")


def _run_json(cmd: list[str], output_path: Optional[str] = None) -> dict[str, Any]:
    """Run a CLI that prints JSON to stdout; optionally save that JSON to a file."""
    stdout = _run(cmd)
    try:
        result = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Expected JSON from {' '.join(cmd[:2])}, got: {stdout[:500]}") from exc
    if output_path:
        Path(output_path).write_text(json.dumps(result, indent=2) + "\n")
    return result


# ─── Registry ────────────────────────────────────────────────────────────────

@mcp.tool(
    description=(
        "List all *Nado tools: install status, version, CLI entrypoints, "
        "input/output types. Call this first to know what is available."
    ),
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def list_nado_tools() -> str:
    return json.dumps(tool_status(), indent=2)


# ─── BamNado ─────────────────────────────────────────────────────────────────
#
# Typical normalised-track workflow:
#   1. bamnado_split_exogenous   — (spike-in only) separate exogenous reads
#   2. bamnado_bam_normalize     — between-sample scale factors (TMM/csaw/DESeq2/spike-in)
#   3. bamnado_bam_coverage      — one BigWig per sample with scale_factor from step 2
#   4. bamnado_bigwig_aggregate  — merge replicates (mean/median/...)
#   5. bamnado_bigwig_compare    — treatment vs control (log-ratio, subtraction, ratio)

@mcp.tool(
    description=(
        "Extract per-bin coverage signal for one chromosome from a sorted, indexed BAM "
        "file via the BamNado Python bindings. Returns signal values in memory, so use "
        "a coarse bin_size for large chromosomes; write a BigWig with "
        "bamnado_bam_coverage instead for genome-wide work. Read filters default to "
        "accepting all reads (min_mapq=0, min_length=0)."
    ),
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def bamnado_get_signal(
    bam_path: str,
    chromosome: str,
    bin_size: int = 50,
    scale_factor: float = 1.0,
    use_fragment: bool = False,
    ignore_scaffold_chromosomes: bool = True,
    strand: BamStrand = "both",
    proper_pairs: bool = False,
    min_mapq: int = 0,
    min_length: int = 0,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcodes: Optional[list[str]] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
) -> dict[str, Any]:
    """
    Args:
        bam_path: Absolute path to a sorted, indexed BAM file (.bai alongside).
        chromosome: Exact contig name from the BAM header ('chr1' or '1').
        bin_size: Coverage bin width in bp. 50 for fine ChIP signal, 1000+ for
            whole-chromosome overviews (the full array is returned).
        scale_factor: Multiplier applied to every bin. Use a scale factor from
            bamnado_bam_normalize, or 1e6 / mapped_reads for CPM. 1.0 = raw counts.
        use_fragment: Count paired-end fragment spans instead of individual reads
            (ATAC-seq / paired ChIP).
        ignore_scaffold_chromosomes: Skip chrUn_*, *_random, EBV and similar.
        strand: both, forward, or reverse.
        proper_pairs: Keep only properly paired reads.
        min_mapq: Minimum mapping quality.
        min_length: Minimum read length in bp.
        max_length: Maximum read length in bp.
        min_fragment_len: Minimum paired-end fragment length.
        max_fragment_len: Maximum paired-end fragment length.
        blacklist: BED file of regions to exclude.
        barcodes: Cell barcodes (CB tag) to keep.
        read_group: Keep only reads from this read group.
        tag: Keep only reads carrying this two-letter SAM tag.
        tag_value: Required value for tag.

    Returns:
        Dict with 'chromosome', 'bin_size', 'n_bins', 'total', 'max' and
        'signal' (one float per bin across the chromosome).
    """
    try:
        from bamnado import ReadFilter, get_signal_for_chromosome
    except ImportError:
        raise RuntimeError(_install_hint("bamnado", "bamnado"))
    if tag_value and not tag:
        raise ValueError("tag_value requires tag.")

    read_filter = ReadFilter(
        min_mapq=min_mapq,
        proper_pair=proper_pairs,
        min_length=min_length,
        max_length=max_length,
        strand=strand,
        min_fragment_length=min_fragment_len,
        max_fragment_length=max_fragment_len,
        blacklist_bed=blacklist,
        whitelisted_barcodes=barcodes,
        read_group=read_group,
        filter_tag=tag,
        filter_tag_value=tag_value,
    )
    arr = get_signal_for_chromosome(
        bam_path=bam_path,
        chromosome_name=chromosome,
        bin_size=bin_size,
        scale_factor=scale_factor,
        use_fragment=use_fragment,
        ignore_scaffold_chromosomes=ignore_scaffold_chromosomes,
        read_filter=read_filter,
    )
    return {
        "chromosome": chromosome,
        "bin_size": bin_size,
        "n_bins": len(arr),
        "total": float(arr.sum()) if len(arr) else 0.0,
        "max": float(arr.max()) if len(arr) else 0.0,
        "signal": arr.tolist(),
    }


@mcp.tool(
    description=(
        "Generate a bedGraph or BigWig coverage track from one sorted, indexed BAM "
        "using `bamnado bam-coverage`. Format follows output_path's extension "
        "(.bw/.bigwig or .bedgraph/.bdg). For between-sample comparisons, get a "
        "scale_factor from bamnado_bam_normalize and leave normalize='raw'. For "
        "ATAC-seq set fragment_counts=True; restrict fragment classes with "
        "min_fragment_len/max_fragment_len."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_bam_coverage(
    bam_path: str,
    output_path: str,
    bin_size: Optional[int] = 50,
    normalize: BamNormalize = "raw",
    scale_factor: Optional[float] = None,
    fragment_counts: bool = False,
    shift: str = "0,0,0,0",
    truncate: Optional[str] = None,
    ignore_scaffolds: bool = False,
    threads: int = 6,
    strand: BamStrand = "both",
    proper_pairs: bool = False,
    min_mapq: int = 20,
    min_length: int = 20,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcode_allowlist: Optional[str] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
    ignore_duplicates: bool = False,
    ignore_secondary: bool = False,
    ignore_supplementary: bool = False,
) -> str:
    """
    Args:
        bam_path: Sorted, indexed BAM file.
        output_path: Destination bedGraph or BigWig path. Extension controls format.
        bin_size: Coverage bin width in bp. 10-50 for fine signal, 100+ for quick tests.
        normalize: raw, cpm, or rpkm. Use raw with scale_factor from bamnado_bam_normalize.
        scale_factor: Multiplier applied to final signal values.
        fragment_counts: Count paired-end fragment spans instead of individual reads.
        shift: Read/fragment end shifts as L,R,FL,FR. Default is no shift.
        truncate: Trim read/fragment ends as L,R,FL,FR.
        ignore_scaffolds: Skip scaffold/unplaced chromosomes.
        threads: Threads for BigWig writing.
        strand: both, forward, or reverse.
        proper_pairs: Keep only properly paired reads.
        min_mapq: Minimum mapping quality.
        min_length: Minimum read length in bp.
        max_length: Maximum read length in bp.
        min_fragment_len: Minimum paired-end fragment length (TLEN).
        max_fragment_len: Maximum paired-end fragment length (TLEN).
        blacklist: BED file of regions to exclude.
        barcode_allowlist: Text file of barcodes (CB tag) to keep, one per line.
        read_group: Keep only reads from this read group.
        tag: Keep only reads carrying this two-letter SAM tag.
        tag_value: Required value for tag.
        ignore_duplicates: Exclude PCR/optical duplicates (needs duplicate-marked BAM).
        ignore_secondary: Exclude secondary alignments.
        ignore_supplementary: Exclude supplementary alignments.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    args = ["bamnado", "bam-coverage", "--bam", bam_path, "--output", output_path]
    params = locals()
    _add_coverage_args(args, **_pick(params, _COVERAGE_KEYS))
    _add_read_filter_args(args, **_pick(params, _READ_FILTER_KEYS))
    output = _run(args)
    return output or f"Coverage written to {output_path}"



@mcp.tool(
    description=(
        "Merge coverage from multiple sorted, indexed BAM files (e.g. technical "
        "replicates) into one bedGraph or BigWig using `bamnado multi-bam-coverage`. "
        "To average already-normalised samples, prefer bamnado_bigwig_aggregate."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_multi_bam_coverage(
    bam_paths: list[str],
    output_path: str,
    bin_size: Optional[int] = 50,
    normalize: BamNormalize = "raw",
    scale_factor: Optional[float] = None,
    fragment_counts: bool = False,
    shift: str = "0,0,0,0",
    truncate: Optional[str] = None,
    ignore_scaffolds: bool = False,
    threads: int = 6,
    strand: BamStrand = "both",
    proper_pairs: bool = False,
    min_mapq: int = 20,
    min_length: int = 20,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcode_allowlist: Optional[str] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
    ignore_duplicates: bool = False,
    ignore_secondary: bool = False,
    ignore_supplementary: bool = False,
) -> str:
    """
    Args:
        bam_paths: Input BAM files to merge into one coverage track.
        output_path: Destination bedGraph or BigWig path.
        bin_size: Coverage bin width in bp.
        normalize: raw, cpm, or rpkm.
        scale_factor: Multiplier applied to final signal values.
        fragment_counts: Count paired-end fragment spans instead of individual reads.
        shift: Read/fragment end shifts as L,R,FL,FR.
        truncate: Trim read/fragment ends as L,R,FL,FR.
        ignore_scaffolds: Skip scaffold/unplaced chromosomes.
        threads: Threads for BigWig writing.
        strand: both, forward, or reverse.
        proper_pairs: Keep only properly paired reads.
        min_mapq: Minimum mapping quality.
        min_length: Minimum read length in bp.
        max_length: Maximum read length in bp.
        min_fragment_len: Minimum paired-end fragment length (TLEN).
        max_fragment_len: Maximum paired-end fragment length (TLEN).
        blacklist: BED file of regions to exclude.
        barcode_allowlist: Text file of barcodes (CB tag) to keep, one per line.
        read_group: Keep only reads from this read group.
        tag: Keep only reads carrying this two-letter SAM tag.
        tag_value: Required value for tag.
        ignore_duplicates: Exclude PCR/optical duplicates (needs duplicate-marked BAM).
        ignore_secondary: Exclude secondary alignments.
        ignore_supplementary: Exclude supplementary alignments.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    if not bam_paths:
        raise ValueError("bam_paths must contain at least one BAM file.")
    args = ["bamnado", "multi-bam-coverage", "--output", output_path]
    for bam in bam_paths:
        args += ["--bams", bam]
    params = locals()
    _add_coverage_args(args, **_pick(params, _COVERAGE_KEYS))
    _add_read_filter_args(args, **_pick(params, _READ_FILTER_KEYS))
    output = _run(args)
    return output or f"Coverage written to {output_path}"



@mcp.tool(
    description=(
        "Compute between-sample scaling factors from BAM files using "
        "`bamnado bam-normalize`. Methods: csaw-background (default; TMM on large "
        "background bins, robust for ChIP/CUT&Tag with differing enrichment), tmm, "
        "median-of-ratios (DESeq2-style), cpm (depth only), spike-in (needs "
        "exogenous_prefix). Returns JSON with sample_names, library_sizes, "
        "norm_factors and scale_factors; pass each scale factor to "
        "bamnado_bam_coverage(scale_factor=...) or all of them to "
        "bamnado_bigwig_aggregate(scale_factors=...). Reads every BAM: run on the "
        "cluster for large inputs."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_bam_normalize(
    bam_paths: Optional[list[str]] = None,
    sample_sheet: Optional[str] = None,
    method: BamNormMethod = "csaw-background",
    bin_size: int = 10000,
    exclude_top_percent: float = 5.0,
    reference_sample: Optional[str] = None,
    logratio_trim: float = 0.3,
    sum_trim: float = 0.05,
    exogenous_prefix: Optional[str] = None,
    fragment_counts: bool = False,
    ignore_scaffolds: bool = False,
    counts_out: Optional[str] = None,
    output_path: Optional[str] = None,
    strand: BamStrand = "both",
    proper_pairs: bool = False,
    min_mapq: int = 20,
    min_length: int = 20,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcode_allowlist: Optional[str] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
    ignore_duplicates: bool = False,
    ignore_secondary: bool = False,
    ignore_supplementary: bool = False,
) -> dict[str, Any]:
    """
    Args:
        bam_paths: BAM files, one per sample. Sample names are the file stems.
        sample_sheet: CSV with `sample` and `bam` columns. Alternative to bam_paths.
        method: csaw-background, tmm, median-of-ratios, cpm, or spike-in.
        bin_size: Background window size in bp (ignored for spike-in).
        exclude_top_percent: Percent of highest-count bins dropped (csaw-background).
        reference_sample: Sample name to use as the TMM reference.
        logratio_trim: TMM trim fraction for M-values.
        sum_trim: TMM trim fraction for A-values.
        exogenous_prefix: Spike-in contig prefix, e.g. 'dm6_' (method='spike-in').
        fragment_counts: Count paired-end fragments instead of reads.
        ignore_scaffolds: Skip scaffold/unplaced chromosomes.
        counts_out: Optional TSV path for the bin count matrix (QC, M-A plots).
        output_path: Optional path to also save the JSON result.
        strand: both, forward, or reverse.
        proper_pairs: Keep only properly paired reads.
        min_mapq: Minimum mapping quality.
        min_length: Minimum read length in bp.
        max_length: Maximum read length in bp.
        min_fragment_len: Minimum paired-end fragment length (TLEN).
        max_fragment_len: Maximum paired-end fragment length (TLEN).
        blacklist: BED file of regions to exclude.
        barcode_allowlist: Text file of barcodes (CB tag) to keep, one per line.
        read_group: Keep only reads from this read group.
        tag: Keep only reads carrying this two-letter SAM tag.
        tag_value: Required value for tag.
        ignore_duplicates: Exclude PCR/optical duplicates (needs duplicate-marked BAM).
        ignore_secondary: Exclude secondary alignments.
        ignore_supplementary: Exclude supplementary alignments.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    if bool(bam_paths) == bool(sample_sheet):
        raise ValueError("Provide exactly one of bam_paths or sample_sheet.")
    if method == "spike-in" and not exogenous_prefix:
        raise ValueError("method='spike-in' requires exogenous_prefix.")
    args = ["bamnado", "bam-normalize", "--method", method, "--format", "json"]
    for bam in bam_paths or []:
        args += ["--bams", bam]
    if sample_sheet:
        args += ["--sample-sheet", sample_sheet]
    args += [
        "--bin-size", str(bin_size),
        "--exclude-top-percent", str(exclude_top_percent),
        "--logratio-trim", str(logratio_trim),
        "--sum-trim", str(sum_trim),
    ]
    if reference_sample:
        args += ["--reference-sample", reference_sample]
    if exogenous_prefix:
        args += ["--exogenous-prefix", exogenous_prefix]
    if fragment_counts:
        args.append("--fragment-counts")
    if ignore_scaffolds:
        args.append("--ignore-scaffolds")
    if counts_out:
        args += ["--counts-out", counts_out]
    _add_read_filter_args(args, **_pick(locals(), _READ_FILTER_KEYS))
    return _run_json(args, output_path)



@mcp.tool(
    description=(
        "Compare two BigWig files bin by bin using `bamnado bigwig-compare` "
        "(e.g. treatment vs input/control). comparison: subtraction, ratio, or "
        "log-ratio; set pseudocount for ratio/log-ratio to avoid division by zero."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_bigwig_compare(
    bw1: str,
    bw2: str,
    output_path: str,
    comparison: Literal["subtraction", "ratio", "log-ratio"],
    bin_size: int = 50,
    pseudocount: Optional[float] = None,
    scale_factor_bw1: Optional[float] = None,
    scale_factor_bw2: Optional[float] = None,
    threads: int = 6,
) -> str:
    """
    Args:
        bw1: First BigWig input (numerator / minuend).
        bw2: Second BigWig input (denominator / subtrahend).
        output_path: Output BigWig path.
        comparison: subtraction, ratio, or log-ratio.
        bin_size: Bin size for comparison.
        pseudocount: Value added to both tracks before comparison.
        scale_factor_bw1: Scale factor applied to bw1 before comparison.
        scale_factor_bw2: Scale factor applied to bw2 before comparison.
        threads: Threads for BigWig writing.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    args = [
        "bamnado", "bigwig-compare",
        "--bw1", bw1,
        "--bw2", bw2,
        "--output", output_path,
        "--comparison", comparison,
        "--bin-size", str(bin_size),
        "--threads", str(threads),
    ]
    if pseudocount is not None:
        args += ["--pseudocount", str(pseudocount)]
    if scale_factor_bw1 is not None:
        args += ["--scale-factor-bw1", str(scale_factor_bw1)]
    if scale_factor_bw2 is not None:
        args += ["--scale-factor-bw2", str(scale_factor_bw2)]
    output = _run(args)
    return output or f"BigWig comparison written to {output_path}"


@mcp.tool(
    description=(
        "Aggregate multiple BigWig files into one BigWig using "
        "`bamnado bigwig-aggregate` (e.g. average replicates). method: sum, mean, "
        "median, max, or min. scale_factors (one per input, e.g. from "
        "bamnado_bam_normalize) are applied before aggregation."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_bigwig_aggregate(
    bigwig_paths: list[str],
    output_path: str,
    method: Literal["sum", "mean", "median", "max", "min"],
    bin_size: int = 50,
    pseudocount: Optional[float] = None,
    scale_factors: Optional[list[float]] = None,
    threads: int = 6,
) -> str:
    """
    Args:
        bigwig_paths: BigWig files to aggregate.
        output_path: Output BigWig path.
        method: sum, mean, median, max, or min.
        bin_size: Bin size for aggregation.
        pseudocount: Value added to all inputs before aggregation.
        scale_factors: Per-file scale factors, in the same order as bigwig_paths.
        threads: Threads for BigWig writing.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    if not bigwig_paths:
        raise ValueError("bigwig_paths must contain at least one BigWig file.")
    if scale_factors is not None and len(scale_factors) != len(bigwig_paths):
        raise ValueError(
            f"scale_factors has {len(scale_factors)} values for "
            f"{len(bigwig_paths)} BigWig files; give one per file."
        )
    args = [
        "bamnado", "bigwig-aggregate",
        "--output", output_path,
        "--method", method,
        "--bin-size", str(bin_size),
        "--threads", str(threads),
    ]
    for bigwig in bigwig_paths:
        args += ["--bigwigs", bigwig]
    if pseudocount is not None:
        args += ["--pseudocount", str(pseudocount)]
    if scale_factors is not None:
        args.append("--scale-factors")
        args += [str(scale_factor) for scale_factor in scale_factors]
    output = _run(args)
    return output or f"BigWig aggregate written to {output_path}"


@mcp.tool(
    description=(
        "Collapse adjacent equal-score bins in a bedGraph file using "
        "`bamnado collapse-bedgraph`, shrinking it without changing the signal."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_collapse_bedgraph(
    input_path: str,
    output_path: str,
) -> str:
    """
    Args:
        input_path: Input bedGraph path.
        output_path: Output bedGraph path.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    output = _run([
        "bamnado", "collapse-bedgraph", "--input", input_path, "--output", output_path,
    ])
    return output or f"Collapsed bedGraph written to {output_path}"


@mcp.tool(
    description=(
        "Write the reads that pass BamNado read filters to a new BAM using "
        "`bamnado split` (e.g. nucleosome-free ATAC fragments with "
        "max_fragment_len=120, one cell's reads with tag='CB')."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_split(
    input_path: str,
    output_prefix: str,
    strand: BamStrand = "both",
    proper_pairs: bool = False,
    min_mapq: int = 20,
    min_length: int = 20,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcode_allowlist: Optional[str] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
    ignore_duplicates: bool = False,
    ignore_secondary: bool = False,
    ignore_supplementary: bool = False,
) -> str:
    """
    Args:
        input_path: Input BAM file.
        output_prefix: Output prefix.
        strand: both, forward, or reverse.
        proper_pairs: Keep only properly paired reads.
        min_mapq: Minimum mapping quality.
        min_length: Minimum read length in bp.
        max_length: Maximum read length in bp.
        min_fragment_len: Minimum paired-end fragment length (TLEN).
        max_fragment_len: Maximum paired-end fragment length (TLEN).
        blacklist: BED file of regions to exclude.
        barcode_allowlist: Text file of barcodes (CB tag) to keep, one per line.
        read_group: Keep only reads from this read group.
        tag: Keep only reads carrying this two-letter SAM tag.
        tag_value: Required value for tag.
        ignore_duplicates: Exclude PCR/optical duplicates (needs duplicate-marked BAM).
        ignore_secondary: Exclude secondary alignments.
        ignore_supplementary: Exclude supplementary alignments.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    args = ["bamnado", "split", "--input", input_path, "--output", output_prefix]
    _add_read_filter_args(args, **_pick(locals(), _READ_FILTER_KEYS))
    output = _run(args)
    return output or f"Filtered BAM written with prefix {output_prefix}"



@mcp.tool(
    description=(
        "Split a BAM into endogenous and exogenous (spike-in) reads using "
        "`bamnado split-exogenous`. Exogenous reads are those aligned to contigs "
        "whose names start with exogenous_prefix (e.g. 'dm6_'). Set stats_path to "
        "record read counts per genome for spike-in normalisation."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_split_exogenous(
    input_path: str,
    output_prefix: str,
    exogenous_prefix: str,
    stats_path: Optional[str] = None,
    strand: BamStrand = "both",
    proper_pairs: bool = False,
    min_mapq: int = 20,
    min_length: int = 20,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcode_allowlist: Optional[str] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
    ignore_duplicates: bool = False,
    ignore_secondary: bool = False,
    ignore_supplementary: bool = False,
) -> str:
    """
    Args:
        input_path: Input BAM file aligned to a combined endogenous + spike-in genome.
        output_prefix: Output prefix.
        exogenous_prefix: Reference-name prefix identifying exogenous contigs.
        stats_path: Optional summary statistics output path.
        strand: both, forward, or reverse.
        proper_pairs: Keep only properly paired reads.
        min_mapq: Minimum mapping quality.
        min_length: Minimum read length in bp.
        max_length: Maximum read length in bp.
        min_fragment_len: Minimum paired-end fragment length (TLEN).
        max_fragment_len: Maximum paired-end fragment length (TLEN).
        blacklist: BED file of regions to exclude.
        barcode_allowlist: Text file of barcodes (CB tag) to keep, one per line.
        read_group: Keep only reads from this read group.
        tag: Keep only reads carrying this two-letter SAM tag.
        tag_value: Required value for tag.
        ignore_duplicates: Exclude PCR/optical duplicates (needs duplicate-marked BAM).
        ignore_secondary: Exclude secondary alignments.
        ignore_supplementary: Exclude supplementary alignments.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    args = [
        "bamnado", "split-exogenous",
        "--input", input_path,
        "--output", output_prefix,
        "--exogenous-prefix", exogenous_prefix,
    ]
    if stats_path:
        args += ["--stats", stats_path]
    _add_read_filter_args(args, **_pick(locals(), _READ_FILTER_KEYS))
    output = _run(args)
    return output or f"Endogenous/exogenous BAMs written with prefix {output_prefix}"



@mcp.tool(
    description=(
        "Filter and/or adjust reads in a BAM file using `bamnado modify`. "
        "Set tn5_shift=True to apply the standard Tn5 offset (+4/-5) for ATAC-seq."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def bamnado_modify(
    input_path: str,
    output_prefix: str,
    tn5_shift: bool = False,
    strand: BamStrand = "both",
    proper_pairs: bool = False,
    min_mapq: int = 20,
    min_length: int = 20,
    max_length: int = 1000,
    min_fragment_len: Optional[int] = None,
    max_fragment_len: Optional[int] = None,
    blacklist: Optional[str] = None,
    barcode_allowlist: Optional[str] = None,
    read_group: Optional[str] = None,
    tag: Optional[str] = None,
    tag_value: Optional[str] = None,
    ignore_duplicates: bool = False,
    ignore_secondary: bool = False,
    ignore_supplementary: bool = False,
) -> str:
    """
    Args:
        input_path: Input BAM file.
        output_prefix: Output prefix.
        tn5_shift: Apply the standard Tn5 offset.
        strand: both, forward, or reverse.
        proper_pairs: Keep only properly paired reads.
        min_mapq: Minimum mapping quality.
        min_length: Minimum read length in bp.
        max_length: Maximum read length in bp.
        min_fragment_len: Minimum paired-end fragment length (TLEN).
        max_fragment_len: Maximum paired-end fragment length (TLEN).
        blacklist: BED file of regions to exclude.
        barcode_allowlist: Text file of barcodes (CB tag) to keep, one per line.
        read_group: Keep only reads from this read group.
        tag: Keep only reads carrying this two-letter SAM tag.
        tag_value: Required value for tag.
        ignore_duplicates: Exclude PCR/optical duplicates (needs duplicate-marked BAM).
        ignore_secondary: Exclude secondary alignments.
        ignore_supplementary: Exclude supplementary alignments.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    args = ["bamnado", "modify", "--input", input_path, "--output", output_prefix]
    _add_read_filter_args(args, **_pick(locals(), _READ_FILTER_KEYS))
    if tn5_shift:
        args.append("--tn5-shift")
    output = _run(args)
    return output or f"Modified BAM written with prefix {output_prefix}"



@mcp.tool(
    description=(
        "Infer the scaling factor and library size behind a CPM/RPKM-normalised "
        "BigWig using `bamnado bigwig-infer-scale`, e.g. to recover raw-count "
        "scaling for a public track. Returns JSON including scale_factor, "
        "library_size, bin_size, confident and warnings."
    ),
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def bamnado_bigwig_infer_scale(
    bigwig_path: str,
    output_path: Optional[str] = None,
    min_stable_streak: int = 50000,
    max_starts: int = 512,
) -> dict[str, Any]:
    """
    Args:
        bigwig_path: Input CPM/RPKM-normalised BigWig file.
        output_path: Optional path to also save the JSON result.
        min_stable_streak: Stop scanning a chromosome after this many intervals
            with no new minimum. 0 scans everything (slower, more thorough).
        max_starts: Interval starts sampled to infer the bin size.
    """
    _require_cli("bamnado", "bamnado", "bamnado")
    return _run_json(
        [
            "bamnado", "bigwig-infer-scale",
            "--bigwig", bigwig_path,
            "--format", "json",
            "--min-stable-streak", str(min_stable_streak),
            "--max-starts", str(max_starts),
        ],
        output_path,
    )


# ─── MCCNado ─────────────────────────────────────────────────────────────────
#
# MCC pipeline order:
#   Step 1  mccnado_deduplicate_fastq      — PCR dedup on raw FASTQs (pre-alignment)
#   [external]  align with BWA-MEM2
#   Step 2  mccnado_annotate_bam           — add VP/OC/RT tags (BAM sorted by name)
#   Step 3  mccnado_deduplicate_bam        — coordinate dedup using annotation tags
#   Step 4  mccnado_split_viewpoint_reads  — split into per-viewpoint BAMs
#   Step 5  mccnado_identify_ligation_junctions — per-viewpoint cooler files
#   Step 6  mccnado_extract_ligation_stats — JSON cis/trans stats (parallel with 5)
#   Step 7  mccnado_combine_coolers        — merge per-viewpoint coolers

@mcp.tool(
    description=(
        "MCC Step 1 of 7: Deduplicate paired-end FASTQ files before alignment. "
        "Removes PCR duplicates from raw reads based on sequence identity. "
        "Run before alignment with BWA-MEM2. "
        "Next step: align deduplicated FASTQs, then call mccnado_annotate_bam."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def mccnado_deduplicate_fastq(
    fastq_1: str,
    fastq_2: str,
    output_1: str,
    output_2: str,
    stats_prefix: str,
) -> str:
    """
    Args:
        fastq_1: Path to R1 FASTQ file (gzip-compressed OK).
        fastq_2: Path to R2 FASTQ file (gzip-compressed OK).
        output_1: Output path for deduplicated R1 FASTQ.
        output_2: Output path for deduplicated R2 FASTQ.
        stats_prefix: Filename prefix for statistics output files
            (e.g. 'dedup_stats/sample1' writes 'sample1.json' and 'sample1.txt').
    """
    return _run([
        "mccnado", "deduplicate-fastq",
        fastq_1, fastq_2, output_1, output_2,
        "--stats-prefix", stats_prefix,
    ])


@mcp.tool(
    description=(
        "MCC Step 2 of 7: Annotate an aligned MCC BAM with viewpoint (VP), "
        "on-capture (OC), and reporter (RT) tags needed for all downstream steps. "
        "BAM must be sorted by query name (samtools sort -n) before calling this. "
        "Next step: mccnado_deduplicate_bam."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def mccnado_annotate_bam(bam: str, output: str) -> str:
    """
    Args:
        bam: Path to aligned BAM sorted by query name (samtools sort -n).
            Coordinate-sorted BAMs will fail — sort by name first.
        output: Path for the annotated output BAM.
    """
    return _run(["mccnado", "annotate-bam", bam, output])


@mcp.tool(
    description=(
        "MCC Step 3 of 7: Remove PCR duplicates from an annotated MCC BAM. "
        "Uses coordinate positions together with VP/OC/RT annotation tags "
        "for accurate duplicate detection in MCC data. "
        "Input must be the output of mccnado_annotate_bam. "
        "Next step: mccnado_split_viewpoint_reads."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def mccnado_deduplicate_bam(bam: str, output: str) -> str:
    """
    Args:
        bam: Annotated BAM from mccnado_annotate_bam (coordinate-sorted is fine here).
        output: Path for the deduplicated output BAM.
    """
    return _run(["mccnado", "deduplicate-bam", bam, output])


@mcp.tool(
    description=(
        "MCC Step 4 of 7: Split a deduplicated MCC BAM by viewpoint into separate BAM files. "
        "Each output BAM contains reads from a single viewpoint for independent analysis. "
        "Input must be the output of mccnado_deduplicate_bam. "
        "Next step: mccnado_identify_ligation_junctions on each viewpoint BAM."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def mccnado_split_viewpoint_reads(bam: str, output: str) -> str:
    """
    Args:
        bam: Deduplicated, annotated BAM from mccnado_deduplicate_bam.
        output: Output directory where per-viewpoint BAM files will be written.
    """
    return _run(["mccnado", "split-viewpoint-reads", bam, output])


@mcp.tool(
    description=(
        "MCC Step 5 of 7: Identify ligation junctions in an MCC BAM and write "
        "per-viewpoint cooler files to the output directory. "
        "Can be run in parallel with mccnado_extract_ligation_stats (Step 6). "
        "Next step: mccnado_combine_coolers to merge the per-viewpoint coolers."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def mccnado_identify_ligation_junctions(bam: str, outdir: str) -> str:
    """
    Args:
        bam: Annotated, deduplicated BAM (output of mccnado_deduplicate_bam
            or a per-viewpoint BAM from mccnado_split_viewpoint_reads).
        outdir: Directory where per-viewpoint .cool files will be written.
            One cooler file is created per viewpoint.
    """
    return _run(["mccnado", "identify-ligation-junctions", bam, outdir])


@mcp.tool(
    description=(
        "MCC Step 6 of 7 (parallel with Step 5): Compute ligation junction statistics "
        "from an MCC BAM and write a JSON/TSV report. "
        "Reports cis- vs. trans-interaction ratios and junction counts per viewpoint. "
        "Can be run concurrently with mccnado_identify_ligation_junctions."
    ),
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def mccnado_extract_ligation_stats(bam: str, stats_output: str) -> str:
    """
    Args:
        bam: Annotated, deduplicated BAM (output of mccnado_deduplicate_bam).
        stats_output: Path for the output stats file (JSON or TSV depending on extension).
    """
    return _run(["mccnado", "extract-ligation-stats", bam, stats_output])


@mcp.tool(
    description=(
        "MCC Step 7 of 7: Merge multiple per-viewpoint ligation junction cooler files "
        "into a single multi-viewpoint cooler. "
        "Input cooler files are produced by mccnado_identify_ligation_junctions."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def mccnado_combine_coolers(cooler_files: list[str], output: str) -> str:
    """
    Args:
        cooler_files: List of per-viewpoint .cool files from
            mccnado_identify_ligation_junctions. All must share the same
            resolution and reference genome.
        output: Output path for the merged multi-viewpoint cooler file.
    """
    return _run(
        ["mccnado", "combine-ligation-junction-coolers"] + cooler_files + ["--output", output]
    )


# ─── PlotNado ────────────────────────────────────────────────────────────────

_PLOTNADO_YAML_SCHEMA = """\
YAML template schema:
  genome: hg38          # genome build; enables gene guides (hg38, mm10, dm6, ...)
  width: 12.0           # figure width in inches
  track_height: 1.0     # default panel height multiplier
  guides:
    genes: true         # add gene annotation panel (requires genome: set)
  tracks:               # ordered list of panels, rendered top-to-bottom
    - path: sample.bw
      type: bigwig      # track type -- see valid types below
      title: My Signal
      color: "#1f77b4"  # any matplotlib colour string or name
      height: 1.5       # relative panel height (multiplies track_height)
      style: fill       # fill | fragment | scatter | std  (bigwig only)
      group: grp1       # shared autoscale/colour group reference
      options: {}       # extra kwargs forwarded to the figure method
  groups:               # optional shared-scale group definitions
    - name: grp1
      autoscale: true
      autocolor: true

Valid track types (aliases in parentheses):
  bigwig (bw, signal, bedgraph)  -- continuous signal from BigWig file
  bed (annotation)               -- BED/BigBed intervals or peaks
  narrowpeak                     -- ENCODE narrowPeak with score and summit display
  genes (gene)                   -- gene models (requires genome: key to be set)
  links                          -- paired anchors / loops from BEDPE-like file
  overlay (bigwig_overlay)       -- multiple BigWig signals on one shared y-axis
  scalebar (scale)               -- scale bar panel
  axis                           -- y-axis reference panel
  spacer                         -- blank gap between panels\
"""

_PLOTNADO_REGION_NOTE = (
    "region: genomic window as 'chrN:start-end', "
    "e.g. 'chr1:1,000,000-1,100,000' (commas optional)."
)

_PLOTNADO_OUTPUT_NOTE = (
    "output_path: file extension sets format -- .png, .svg, or .pdf."
)

@mcp.tool(
    description=(
        "Render a genomic figure from a plotnado YAML template file. "
        "Generate a starter template with plotnado_init_template, then edit it, "
        "then render it here. "
        + _PLOTNADO_REGION_NOTE + " "
        + _PLOTNADO_OUTPUT_NOTE + "\n\n"
        + _PLOTNADO_YAML_SCHEMA
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def plotnado_from_template(
    template_yaml: str,
    region: str,
    output_path: str,
    dpi: int = 300,
    theme: str = "publication",
) -> str:
    """
    Args:
        template_yaml: Path to a YAML config file matching the schema described
            above. Generate a starter with plotnado_init_template, then edit it
            to adjust colours, heights, and track order before rendering.
        region: Genomic window to render, e.g. 'chr1:1,000,000-1,100,000'.
            Commas in coordinates are optional.
        output_path: Destination file. Extension sets format: .png, .svg, or .pdf.
        dpi: Raster resolution in dots per inch. 300 for publication figures,
            150 for quick preview.
        theme: Visual theme. 'publication' gives clean, minimal axes suitable
            for papers. 'default' uses standard matplotlib styling.
    """
    try:
        from plotnado.figure import GenomicFigure
    except ImportError:
        raise RuntimeError(_install_hint("plotnado", "plotnado"))

    fig = GenomicFigure.from_template(template_yaml, theme=theme)
    fig.save(output_path, region=region, dpi=dpi)
    return f"Saved to {output_path}"


@mcp.tool(
    description=(
        "Render a genomic figure from a saved IGV session XML file. "
        "Uses the session's stored locus if region is not provided. "
        + _PLOTNADO_REGION_NOTE + " "
        + _PLOTNADO_OUTPUT_NOTE
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def plotnado_from_igv_session(
    session_xml: str,
    output_path: str,
    region: Optional[str] = None,
    dpi: int = 300,
    theme: str = "publication",
) -> str:
    """
    Args:
        session_xml: Path to a saved IGV session XML file (File -> Save Session
            in IGV). Track order, colours, and locus are read from the session.
        output_path: Destination file. Extension sets format: .png, .svg, or .pdf.
        region: Override the session's stored locus with a custom window,
            e.g. 'chr1:1,000,000-1,100,000'. If omitted, the session locus is used.
        dpi: Raster resolution. 300 for publication, 150 for preview.
        theme: 'publication' for clean axes; 'default' for standard matplotlib.
    """
    try:
        from plotnado.figure import GenomicFigure
    except ImportError:
        raise RuntimeError(_install_hint("plotnado", "plotnado"))

    fig, session_locus = GenomicFigure.from_igv_session(session_xml, theme=theme)
    locus = region or session_locus
    if locus is None:
        raise ValueError("No region in session and none provided")
    fig.save(output_path, region=locus, dpi=dpi)
    return f"Saved to {output_path}"


@mcp.tool(
    description=(
        "Build and render a genomic figure from a list of track specifications -- "
        "no YAML file needed. Each element in 'tracks' is a dict with a 'type' key "
        "plus type-specific params. Track dict examples:\n"
        '  {"type": "bigwig",     "path": "s.bw",  "title": "Signal", "color": "#1f77b4", "style": "fill"}\n'
        '  {"type": "bed",        "path": "p.bed",  "title": "Peaks",  "show_labels": true}\n'
        '  {"type": "narrowpeak", "path": "p.narrowPeak", "color_by": "score"}\n'
        '  {"type": "genes",      "title": "Genes"}   (requires genome set in GenomicFigure)\n'
        '  {"type": "links",      "path": "loops.bedpe", "color_by_score": true}\n'
        '  {"type": "overlay",    "paths": ["a.bw","b.bw"], "titles": ["A","B"]}\n'
        '  {"type": "scalebar"}\n'
        '  {"type": "axis"}\n'
        '  {"type": "spacer"}\n\n'
        + _PLOTNADO_REGION_NOTE + " "
        + _PLOTNADO_OUTPUT_NOTE
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def plotnado_build(
    tracks: list[dict[str, Any]],
    region: str,
    output_path: str,
    dpi: int = 300,
    theme: str = "publication",
    width: float = 12,
    highlight_regions: Optional[list[str]] = None,
) -> str:
    """
    Args:
        tracks: Ordered list of track specification dicts, rendered top-to-bottom.
            Each dict must have a 'type' key (see description for valid types and
            examples). Additional keys are type-specific parameters.
        region: Genomic window to render, e.g. 'chr1:1,000,000-1,100,000'.
        output_path: Destination file. Extension sets format: .png, .svg, or .pdf.
        dpi: Raster resolution. 300 for publication, 150 for preview.
        theme: 'publication' for clean axes; 'default' for standard matplotlib.
        width: Figure width in inches (default 12).
        highlight_regions: Optional list of 'chrN:start-end' windows to shade
            behind all tracks, e.g. to highlight a peak or regulatory element.
    """
    try:
        from plotnado.figure import GenomicFigure
    except ImportError:
        raise RuntimeError(_install_hint("plotnado", "plotnado"))

    fig = GenomicFigure(width=width, theme=theme)
    for track_spec in tracks:
        spec = dict(track_spec)
        track_type = spec.pop("type")
        fig.add_track(track_type, **spec)
    if highlight_regions:
        for hr in highlight_regions:
            fig.highlight(hr)
    fig.save(output_path, region=region, dpi=dpi)
    return f"Saved to {output_path}"


@mcp.tool(
    description=(
        "Infer a plotnado YAML template from a list of track files. "
        "Detects file types from extensions (.bw/.bigwig -> bigwig, .bed -> bed, "
        ".narrowPeak -> narrowpeak, .bedpe -> links) and writes a ready-to-edit "
        "template without interactive prompts. Edit it to adjust colours, heights, and order, "
        "then pass it to plotnado_from_template."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def plotnado_init_template(
    input_files: list[str],
    output_yaml: str,
    genome: str = "hg38",
) -> str:
    """
    Args:
        input_files: List of data file paths. Types are auto-detected from
            extensions: .bw/.bigwig -> bigwig, .bed -> bed,
            .narrowPeak -> narrowpeak, .bedpe -> links, .bigBed -> bed.
        output_yaml: Path to write the generated YAML template. Edit this file
            before passing it to plotnado_from_template.
        genome: Genome build name for gene annotation guides
            (e.g. 'hg38', 'mm10', 'dm6', 'hg19').
    """
    _require_cli("plotnado", "plotnado", "plotnado")
    return _run([
        "plotnado", "init", "--auto", "--output", output_yaml, "--genome", genome,
        *input_files,
    ])


# ─── QuantNado ───────────────────────────────────────────────────────────────

@mcp.tool(
    description=(
        "Create a QuantNado Zarr v3 dataset from a list of BAM files. "
        "Quantifies binned coverage for all samples and writes a single Zarr store. "
        "Each BAM becomes one sample; .bai index must exist alongside each BAM. "
        "After creation, use quantnado_dataset_info to inspect sample names and "
        "chromosomes, then quantnado_extract_region or quantnado_call_peaks."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def quantnado_create_dataset(
    bam_files: list[str],
    output_zarr: str,
    chrom_sizes: Optional[str] = None,
    bin_size: int = 200,
    n_workers: int = 4,
) -> str:
    """
    Args:
        bam_files: List of absolute paths to sorted, indexed BAM files.
            One sample per BAM. Each file must have a .bai index alongside it.
        output_zarr: Path for the new Zarr v3 store directory (will be created).
        chrom_sizes: Path to a 2-column TSV (chrom\\tsize). If None, chromosome
            sizes are read from the BAM headers. Provide this when BAMs have
            inconsistent headers across samples.
        bin_size: Coverage bin width in bp. 200 is standard for ChIP-seq and
            ATAC-seq. Use 10 for RNA-seq or when fine resolution is needed.
        n_workers: Number of parallel workers for BAM processing. Scale to the
            number of available CPU cores.

    Returns:
        Confirmation string with the output path and list of sample names ingested.
    """
    try:
        from quantnado import QuantNado
    except ImportError:
        raise RuntimeError(_install_hint("quantnado", "quantnado"))

    qn = QuantNado.from_bam_files(
        bam_files=bam_files,
        output_path=output_zarr,
        chrom_sizes=chrom_sizes,
        bin_size=bin_size,
        n_workers=n_workers,
    )
    return f"Dataset created at {output_zarr} with {len(qn.samples)} samples: {qn.samples}"


@mcp.tool(
    description="Return metadata about an existing QuantNado Zarr dataset.",
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def quantnado_dataset_info(dataset_path: str) -> dict[str, Any]:
    """
    Args:
        dataset_path: Path to an existing QuantNado Zarr store directory.

    Returns:
        Dict with 'samples' (list of sample names), 'chromosomes', 'modalities',
        'n_completed' (samples with complete data), and 'chromsizes' mapping.
    """
    try:
        from quantnado import QuantNado
    except ImportError:
        raise RuntimeError(_install_hint("quantnado", "quantnado"))

    qn = QuantNado.open_dataset(dataset_path)
    return {
        "samples": qn.samples,
        "chromosomes": qn.chromosomes,
        "modalities": qn.modalities,
        "n_completed": qn.n_completed,
        "chromsizes": qn.chromsizes,
    }


@mcp.tool(
    description=(
        "Extract coverage signal for a genomic region across samples and save to CSV. "
        "Region format: 'chrN:start-end' (e.g. 'chr1:1000000-2000000'). "
        "Use quantnado_dataset_info to get valid sample names and chromosomes."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def quantnado_extract_region(
    dataset_path: str,
    region: str,
    output_csv: str,
    normalise: Optional[str] = None,
    samples: Optional[list[str]] = None,
) -> str:
    """
    Args:
        dataset_path: Path to an existing QuantNado Zarr store.
        region: Genomic window as 'chrN:start-end', e.g. 'chr1:1000000-2000000'.
        output_csv: Path for the output CSV file (bins x samples).
        normalise: Normalisation method. 'cpm' = counts per million (sequencing
            depth correction), 'rpkm' = reads per kilobase per million (depth +
            feature length correction), None = raw bin counts.
        samples: List of sample names to include (from quantnado_dataset_info).
            None returns all samples in the dataset.
    """
    try:
        from quantnado import QuantNado
    except ImportError:
        raise RuntimeError(_install_hint("quantnado", "quantnado"))

    qn = QuantNado.open_dataset(dataset_path)
    arr = qn.extract_region(region=region, normalise=normalise, samples=samples, as_xarray=True)
    df = arr.to_pandas()
    df.to_csv(output_csv)
    return f"Extracted {region} ({arr.shape}) to {output_csv}"


@mcp.tool(
    description=(
        "Call peaks from a QuantNado dataset and write results to BED. "
        "Choose method by assay type: "
        "'quantile' -- fast threshold, sharp ChIP/ATAC peaks; "
        "'seacr' -- Sparse Enrichment Analysis, designed for CUT&RUN/CUT&TAG low-background data; "
        "'lanceotron' -- ML caller, handles broad and irregular peaks; "
        "'macs3' -- classical ChIP-seq narrow peak calling; "
        "'macs3_broad' -- broad domains (H3K27me3, H3K9me3); "
        "'unet' / 'resnet' -- deep-learning models (require GPU extras)."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def quantnado_call_peaks(
    dataset_path: str,
    output_bed: str,
    method: str = "quantile",
    sample_name: Optional[str] = None,
    blacklist_file: Optional[str] = None,
) -> str:
    """
    Args:
        dataset_path: Path to an existing QuantNado Zarr store.
        output_bed: Path for the output BED file of called peaks.
        method: Peak calling algorithm. Choose based on assay: 'quantile' or
            'lanceotron' for ChIP/ATAC; 'seacr' for CUT&RUN/CUT&TAG;
            'macs3' or 'macs3_broad' for classical ChIP; 'unet'/'resnet'
            for deep-learning-based calling (GPU required).
        sample_name: Name of the sample to call peaks for (from
            quantnado_dataset_info). None calls peaks across all samples.
        blacklist_file: Path to a BED file of regions to exclude from peak
            calling (e.g. ENCODE blacklist for hg38). Optional but recommended.
    """
    try:
        from quantnado import QuantNado
    except ImportError:
        raise RuntimeError(_install_hint("quantnado", "quantnado"))

    qn = QuantNado.open_dataset(dataset_path)
    peaks = qn.call_peaks(
        method=method,
        sample_name=sample_name,
        blacklist_file=Path(blacklist_file) if blacklist_file else None,
    )
    peaks.to_bed(output_bed)
    return f"Called peaks with {method}: {len(peaks)} peaks -> {output_bed}"


@mcp.tool(
    description=(
        "Generate a metaplot (average signal over genomic intervals) and save to PNG. "
        "Useful for visualising signal enrichment at peaks, promoters, or other features."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def quantnado_metaplot(
    dataset_path: str,
    intervals_path: str,
    output_png: str,
    normalise: Optional[str] = "cpm",
    samples: Optional[list[str]] = None,
) -> str:
    """
    Args:
        dataset_path: Path to an existing QuantNado Zarr store.
        intervals_path: Path to a BED file of genomic intervals to average over
            (e.g. peak calls or TSS regions).
        output_png: Output path for the metaplot PNG image.
        normalise: 'cpm', 'rpkm', or None. Defaults to 'cpm'.
        samples: Sample names to include; None = all samples.
    """
    try:
        from quantnado import QuantNado
    except ImportError:
        raise RuntimeError(_install_hint("quantnado", "quantnado"))

    qn = QuantNado.open_dataset(dataset_path)
    fig = qn.metaplot(intervals_path=intervals_path, normalise=normalise, samples=samples)
    fig.savefig(output_png, dpi=150, bbox_inches="tight")
    return f"Metaplot saved to {output_png}"


@mcp.tool(
    description=(
        "Run PCA on genome-wide sample coverage and save a scatter plot to PNG. "
        "Useful for quality control and sample clustering."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def quantnado_pca(
    dataset_path: str,
    output_png: str,
    normalise: Optional[str] = "cpm",
    samples: Optional[list[str]] = None,
) -> str:
    """
    Args:
        dataset_path: Path to an existing QuantNado Zarr store.
        output_png: Output path for the PCA scatter plot PNG.
        normalise: 'cpm', 'rpkm', or None. Defaults to 'cpm'.
        samples: Sample names to include; None = all samples.
    """
    try:
        from quantnado import QuantNado
    except ImportError:
        raise RuntimeError(_install_hint("quantnado", "quantnado"))

    qn = QuantNado.open_dataset(dataset_path)
    fig = qn.pca(normalise=normalise, samples=samples)
    fig.savefig(output_png, dpi=150, bbox_inches="tight")
    return f"PCA plot saved to {output_png}"


@mcp.tool(
    description=(
        "Plot coverage signal at a genomic locus for all (or selected) samples "
        "and save to PNG. Useful for inspecting individual loci across samples."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def quantnado_locus_plot(
    dataset_path: str,
    region: str,
    output_png: str,
    normalise: Optional[str] = "cpm",
    samples: Optional[list[str]] = None,
) -> str:
    """
    Args:
        dataset_path: Path to an existing QuantNado Zarr store.
        region: Genomic window as 'chrN:start-end', e.g. 'chr1:1000000-1010000'.
        output_png: Output path for the locus plot PNG.
        normalise: 'cpm', 'rpkm', or None. Defaults to 'cpm'.
        samples: Sample names to include; None = all samples.
    """
    try:
        from quantnado import QuantNado
    except ImportError:
        raise RuntimeError(_install_hint("quantnado", "quantnado"))

    qn = QuantNado.open_dataset(dataset_path)
    fig = qn.locus_plot(region=region, normalise=normalise, samples=samples)
    fig.savefig(output_png, dpi=150, bbox_inches="tight")
    return f"Locus plot saved to {output_png}"


# ─── TrackNado ───────────────────────────────────────────────────────────────

@mcp.tool(
    description=(
        "Generate a UCSC track hub directory from BigWig/BigBed/BED track files. "
        "Two input modes: (a) pass input_files directly for a flat hub; "
        "(b) pass metadata_csv to drive grouping, colouring, and hierarchy. "
        "The hub must be served over HTTP -- set url_prefix to the public base URL "
        "of output_dir so UCSC can fetch the files. "
        "Either input_files or metadata_csv must be provided."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def tracknado_create(
    output_dir: str,
    input_files: Optional[list[str]] = None,
    metadata_csv: Optional[str] = None,
    genome: str = "hg38",
    hub_name: str = "HUB",
    hub_email: str = "alastair.smith@ndcls.ox.ac.uk",
    color_by: Optional[str] = None,
    supergroup_by: Optional[list[str]] = None,
    subgroup_by: Optional[list[str]] = None,
    url_prefix: str = "https://userweb.molbiol.ox.ac.uk",
    seqnado_layout: bool = False,
) -> str:
    """
    Args:
        output_dir: Local directory where hub files will be written. Contains
            hub.txt, genomes.txt, and trackDb.txt files after generation.
        input_files: List of BigWig, BigBed, or BED file paths. Used when no
            metadata_csv is provided. Track types are auto-detected from extensions.
        metadata_csv: CSV file with a column matching track filenames/paths, plus
            additional metadata columns (e.g. 'condition', 'antibody', 'cell_type').
            These columns drive color_by, supergroup_by, and subgroup_by grouping.
        genome: UCSC genome assembly name shown in the hub (e.g. 'hg38', 'mm10',
            'dm6', 'hg19').
        hub_name: Display name for the hub as shown in the UCSC browser track list.
        hub_email: Contact email address included in hub.txt for UCSC registration.
        color_by: Column name in metadata_csv whose values determine track colours.
            Each unique value gets a distinct colour from a palette.
        supergroup_by: List of metadata column names used to create a SuperTrack
            hierarchy (top-level collapsible groups in UCSC).
        subgroup_by: List of metadata column names used to create a CompositeTrack
            matrix with filter controls in UCSC.
        url_prefix: Base HTTP URL where output_dir will be publicly accessible.
            UCSC fetches hub files via HTTP -- local paths will not work.
            Example: 'https://userweb.molbiol.ox.ac.uk/public/username'.
        seqnado_layout: If True, use SeqNado-specific seqnado_output/ directory
            conventions when locating track files.
    """
    args = [
        "tracknado", "create",
        "--output", output_dir,
        "--genome-name", genome,
        "--hub-name", hub_name,
        "--hub-email", hub_email,
        "--url-prefix", url_prefix,
    ]
    if input_files:
        for f in input_files:
            args += ["--input-files", f]
    if metadata_csv:
        args += ["--metadata", metadata_csv]
    if color_by:
        args += ["--color-by", color_by]
    if supergroup_by:
        for g in supergroup_by:
            args += ["--supergroup-by", g]
    if subgroup_by:
        for g in subgroup_by:
            args += ["--subgroup-by", g]
    if seqnado_layout:
        args.append("--seqnado")
    return _run(args)


# ─── ReguloNado ──────────────────────────────────────────────────────────────

def _require_regulonado() -> None:
    _require_cli("regulonado", "regulonado", "regulonado")


@mcp.tool(
    description=(
        "Build a ReguloNado Hugging Face Arrow DatasetDict from BED intervals, "
        "a reference FASTA, and BigWig signal tracks. The BED fourth column is "
        "used as the fold label for train/validation/test splits. Provide either "
        "explicit bigwig_files or a bigwig_dir. This can be a large CPU/I/O job."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def regulonado_build_dataset(
    bed_file: str,
    fasta_file: str,
    output_dir: str,
    bigwig_files: Optional[list[str]] = None,
    bigwig_dir: Optional[str] = None,
    bigwig_glob: str = "*.bw",
    splits: Optional[list[str]] = None,
    context_length: int = 524_288,
    bin_size: int = 32,
    n_pred_bins: int = 6_144,
    shift_max_bp: int = 0,
    io_threads: int = 8,
    num_proc: int = 1,
    cache_dir: Optional[str] = None,
    writer_batch_size: int = 500,
    stage: bool = False,
    overwrite: bool = False,
    drop_missing: bool = False,
    dedupe_tracks: str = "none",
    profile: bool = False,
    no_fast_path: bool = False,
    n_extract_threads: int = 32,
    signal_sample_chunk: int = 8,
    signal_track_chunk: int = 128,
    arrow_batch_size: int = 8,
    arrow_compression: str = "lz4",
    arrow_write_threads: Optional[int] = None,
    strategy: str = "chrom_pass",
    chroms: Optional[list[str]] = None,
) -> str:
    """
    Args:
        bed_file: BED file of genomic intervals. Column 4 must contain fold labels.
        fasta_file: Reference genome FASTA path. A matching .fai index is required.
        output_dir: Destination directory for the Arrow DatasetDict.
        bigwig_files: Ordered BigWig paths, one per output track. Use this when
            track order matters.
        bigwig_dir: Directory containing BigWigs. Files are sorted by name and
            filtered by bigwig_glob. Use instead of bigwig_files.
        bigwig_glob: Glob used with bigwig_dir, e.g. '*.bw' or '*.bigwig'.
        splits: Optional split definitions in ReguloNado format, e.g.
            ['train:fold0,fold1', 'validation:fold4', 'test:fold3'].
            If omitted, ReguloNado defaults are used.
        context_length: Input sequence length in base pairs.
        bin_size: Signal bin size in base pairs.
        n_pred_bins: Number of bins predicted per sequence.
        shift_max_bp: Shift-augmentation buffer on each side, in base pairs.
        io_threads: Threads for parallel BigWig reads per sample.
        num_proc: Parallel worker processes for dataset generation.
        cache_dir: Optional Arrow/Hugging Face cache directory.
        writer_batch_size: Samples buffered before flushing Arrow shards.
        stage: Copy FASTA and BigWigs to scratch before building.
        overwrite: Regenerate splits that already exist.
        drop_missing: Drop missing BigWig paths instead of raising.
        dedupe_tracks: Track deduplication mode: 'none', 'identity', or 'content'.
        profile: Emit per-phase timing summaries for the fast path.
        no_fast_path: Use the legacy pybigtools path instead of Rust extraction.
        n_extract_threads: Rayon thread count for Rust BigWig extraction.
        signal_sample_chunk: Samples per transpose block.
        signal_track_chunk: Tracks per transpose block.
        arrow_batch_size: Samples per Rust-written Arrow record batch.
        arrow_compression: Arrow IPC compression: 'zstd', 'lz4', or 'none'.
        arrow_write_threads: Concurrent Arrow shard writers. None lets
            ReguloNado choose its default.
        strategy: Build strategy: 'chrom_pass' or 'fast'.
        chroms: Optional chromosomes to include; repeat values are passed as
            repeated --chrom arguments.
    """
    _require_regulonado()
    if bool(bigwig_files) == bool(bigwig_dir):
        raise ValueError("Provide exactly one of bigwig_files or bigwig_dir.")

    args = [
        "regulonado", "build",
        bed_file,
        fasta_file,
        output_dir,
        "--bigwig-glob", bigwig_glob,
        "--context-length", str(context_length),
        "--bin-size", str(bin_size),
        "--n-pred-bins", str(n_pred_bins),
        "--shift-max-bp", str(shift_max_bp),
        "--io-threads", str(io_threads),
        "--num-proc", str(num_proc),
        "--writer-batch-size", str(writer_batch_size),
        "--dedupe-tracks", dedupe_tracks,
        "--n-extract-threads", str(n_extract_threads),
        "--signal-sample-chunk", str(signal_sample_chunk),
        "--signal-track-chunk", str(signal_track_chunk),
        "--arrow-batch-size", str(arrow_batch_size),
        "--arrow-compression", arrow_compression,
        "--strategy", strategy,
    ]
    if bigwig_files:
        for path in bigwig_files:
            args += ["--bigwig", path]
    if bigwig_dir:
        args += ["--bigwig-dir", bigwig_dir]
    if splits:
        for split in splits:
            args += ["--split", split]
    if cache_dir:
        args += ["--cache-dir", cache_dir]
    if stage:
        args.append("--stage")
    if overwrite:
        args.append("--overwrite")
    if drop_missing:
        args.append("--drop-missing")
    if profile:
        args.append("--profile")
    if no_fast_path:
        args.append("--no-fast-path")
    if arrow_write_threads is not None:
        args += ["--arrow-write-threads", str(arrow_write_threads)]
    if chroms:
        for chrom in chroms:
            args += ["--chrom", chrom]

    output = _run(args)
    return output or f"ReguloNado dataset written to {output_dir}"


@mcp.tool(
    description=(
        "Launch ReguloNado model training for a saved Arrow dataset. By default "
        "dry_run=True prints the resolved Python/torchrun command without running "
        "training. Set dry_run=False to start the training job."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def regulonado_train(
    dataset: str,
    output_dir: Optional[str] = None,
    experiment: str = "condition_agnostic_borzoi",
    nproc_per_node: int = 1,
    resume_from_checkpoint: Optional[str] = None,
    init_weights_from_checkpoint: Optional[str] = None,
    max_steps: Optional[int] = None,
    batch_size: Optional[int] = None,
    eval_batch_size: Optional[int] = None,
    learning_rate: Optional[float] = None,
    backbone_lr: Optional[float] = None,
    num_workers: Optional[int] = None,
    no_wandb: bool = False,
    dry_run: bool = True,
    hydra_overrides: Optional[list[str]] = None,
) -> str:
    """
    Args:
        dataset: Saved ReguloNado/Hugging Face dataset directory.
        output_dir: Optional run directory for checkpoints and diagnostics.
        experiment: Hydra experiment config name, e.g. 'head_only_borzoi'.
        nproc_per_node: Use torchrun with this many local processes when >1.
        resume_from_checkpoint: Full Trainer resume from a checkpoint directory,
            or 'true' for latest in output_dir.
        init_weights_from_checkpoint: Warm start model weights only, with a fresh
            optimizer and scheduler.
        max_steps: Override trainer.max_steps.
        batch_size: Override per-device training batch size.
        eval_batch_size: Override per-device eval batch size.
        learning_rate: Override head learning rate.
        backbone_lr: Override backbone learning rate.
        num_workers: Override DataLoader worker count.
        no_wandb: Disable Weights & Biases logging.
        dry_run: If True, print the resolved command without running training.
        hydra_overrides: Additional raw Hydra overrides appended to the command,
            e.g. ['trainer.max_eval_samples=200'].
    """
    _require_regulonado()
    if resume_from_checkpoint and init_weights_from_checkpoint:
        raise ValueError(
            "Set only one of resume_from_checkpoint or init_weights_from_checkpoint."
        )

    args = [
        "regulonado", "train",
        dataset,
        "--experiment", experiment,
        "--nproc-per-node", str(nproc_per_node),
    ]
    if output_dir:
        args += ["--output-dir", output_dir]
    if resume_from_checkpoint:
        args += ["--resume-from-checkpoint", resume_from_checkpoint]
    if init_weights_from_checkpoint:
        args += ["--init-weights-from-checkpoint", init_weights_from_checkpoint]
    if max_steps is not None:
        args += ["--max-steps", str(max_steps)]
    if batch_size is not None:
        args += ["--batch-size", str(batch_size)]
    if eval_batch_size is not None:
        args += ["--eval-batch-size", str(eval_batch_size)]
    if learning_rate is not None:
        args += ["--learning-rate", str(learning_rate)]
    if backbone_lr is not None:
        args += ["--backbone-lr", str(backbone_lr)]
    if num_workers is not None:
        args += ["--num-workers", str(num_workers)]
    if no_wandb:
        args.append("--no-wandb")
    if dry_run:
        args.append("--dry-run")
    if hydra_overrides:
        args.extend(hydra_overrides)

    output = _run(args)
    return output or "ReguloNado training command completed."


@mcp.tool(
    description=(
        "Infer ReguloNado scale factors for all BigWig files in a directory and "
        "write a CSV or parquet file."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def regulonado_scale_bigwigs(
    bigwig_dir: str,
    output_path: str,
    fmt: str = "parquet",
    workers: int = 16,
    glob: str = "*.bw",
) -> str:
    """
    Args:
        bigwig_dir: Directory containing .bw or .bigwig files.
        output_path: Destination CSV or parquet path.
        fmt: Output format: 'parquet' or 'csv'.
        workers: Thread pool size.
        glob: Glob pattern used to find BigWig files.
    """
    _require_regulonado()
    return _run(
        [
            "regulonado", "scale",
            bigwig_dir,
            "--output", output_path,
            "--format", fmt,
            "--workers", str(workers),
            "--glob", glob,
        ]
    )


@mcp.tool(
    description=(
        "Infer original RPKM-to-raw-count scale factors from a ReguloNado "
        "regulonado_metadata.json file. Run regulonado_enrich_metadata afterwards "
        "to write these values into final_track_records before training."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def regulonado_calculate_original_scaling(
    metadata: str,
    output_path: Optional[str] = None,
    fmt: str = "parquet",
    workers: int = 16,
) -> str:
    """
    Args:
        metadata: Path to regulonado_metadata.json.
        output_path: Optional destination. Defaults to scale_factors.<fmt> next
            to the metadata file.
        fmt: Output format: 'parquet' or 'csv'.
        workers: Thread pool size.
    """
    _require_regulonado()
    args = [
        "regulonado", "calculate-original-scaling",
        metadata,
        "--format", fmt,
        "--workers", str(workers),
    ]
    if output_path:
        args += ["--output", output_path]
    return _run(args)


@mcp.tool(
    description=(
        "Compute edgeR-style TMM normalisation factors from a ReguloNado Arrow "
        "dataset and an existing scale-factors file. Run after "
        "regulonado_calculate_original_scaling and before regulonado_enrich_metadata."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def regulonado_calculate_tmm_scaling(
    metadata: str,
    scale_factors: Optional[str] = None,
    output_path: Optional[str] = None,
    fmt: str = "parquet",
    split: str = "train",
    trim_m: float = 0.3,
    trim_a: float = 0.05,
    min_count: float = 1.0,
) -> str:
    """
    Args:
        metadata: Path to regulonado_metadata.json.
        scale_factors: Scale-factors parquet/CSV from original scaling. Defaults
            to scale_factors.<fmt> next to metadata.
        output_path: Optional destination. Defaults to overwriting scale_factors.
        fmt: Output format: 'parquet' or 'csv'.
        split: Dataset split to use for TMM estimation.
        trim_m: Fraction trimmed from each M-value tail.
        trim_a: Fraction trimmed from each A-value tail.
        min_count: Minimum pseudo-count for a region to be included.
    """
    _require_regulonado()
    args = [
        "regulonado", "calculate-tmm-scaling",
        metadata,
        "--format", fmt,
        "--split", split,
        "--trim-m", str(trim_m),
        "--trim-a", str(trim_a),
        "--min-count", str(min_count),
    ]
    if scale_factors:
        args += ["--scale-factors", scale_factors]
    if output_path:
        args += ["--output", output_path]
    return _run(args)


@mcp.tool(
    description=(
        "Write scale_factor, clip_soft, clip_hard, or other selected fields from "
        "a ReguloNado scale-factors parquet/CSV into final_track_records in "
        "regulonado_metadata.json. This updates the metadata file in place."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def regulonado_enrich_metadata(
    metadata: str,
    scale_factors: str,
    fields: Optional[list[str]] = None,
) -> str:
    """
    Args:
        metadata: Path to regulonado_metadata.json to update in place.
        scale_factors: Parquet or CSV file produced by ReguloNado scaling.
        fields: Optional field names to copy. Defaults to ReguloNado's
            scale_factor, clip_soft, and clip_hard.
    """
    _require_regulonado()
    args = ["regulonado", "enrich-metadata", metadata, scale_factors]
    if fields:
        for field in fields:
            args += ["--field", field]
    return _run(args)


@mcp.tool(
    description=(
        "Rechunk/recompress a saved ReguloNado Arrow DatasetDict with ZSTD IPC "
        "compression. Destination directory must not already exist."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def regulonado_recompress_dataset(
    src: str,
    dst: str,
    level: int = 3,
    workers: int = 4,
    max_batch_size: Optional[int] = None,
    remove_src: bool = False,
) -> str:
    """
    Args:
        src: Source saved dataset directory.
        dst: Destination directory; must not exist.
        level: ZSTD compression level.
        workers: Parallel shard workers.
        max_batch_size: Optional maximum rows per Arrow record batch.
        remove_src: Delete source dataset after successful recompression.
    """
    _require_regulonado()
    args = [
        "regulonado", "recompress-dataset",
        src,
        dst,
        "--level", str(level),
        "--workers", str(workers),
    ]
    if max_batch_size is not None:
        args += ["--max-batch-size", str(max_batch_size)]
    if remove_src:
        args.append("--remove-src")
    output = _run(args)
    return output or f"Recompressed ReguloNado dataset written to {dst}"


# ─── SeqNado ─────────────────────────────────────────────────────────────────
#
# Canonical SeqNado workflow:
#   (optional) seqnado_download           -- fetch public FASTQ from GEO/SRA
#   (optional) seqnado_build_genome       -- build and register a reference genome
#   1. seqnado_list_assays                -- confirm assay name and available methods
#   2. seqnado_list_genomes               -- confirm genome name is registered
#   3. seqnado_generate_design            -- parse FASTQs -> metadata CSV
#      [edit metadata CSV: fix sample_id and ip field names]
#   4. seqnado_generate_config            -- generate config YAML
#      [edit config YAML to tune pipeline settings]
#   5. seqnado_run_pipeline dry_run=True  -- validate job graph
#   6. seqnado_run_pipeline dry_run=False -- execute pipeline
#   7. seqnado_pipeline_status            -- check completion

@mcp.tool(
    description=(
        "List all supported SeqNado assay types and available pipeline methods. "
        "Use this first to confirm the correct assay name and supported methods "
        "before calling seqnado_generate_design or seqnado_generate_config. "
        "Canonical workflow: seqnado_list_assays -> seqnado_list_genomes -> "
        "seqnado_generate_design -> seqnado_generate_config -> "
        "seqnado_run_pipeline(dry_run=True) -> seqnado_run_pipeline(dry_run=False)."
    ),
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def seqnado_list_assays() -> dict[str, Any]:
    try:
        from seqnado import (
            Assay, AssaysWithPeakCalling, AssaysWithSpikein, AssaysWithHeatmaps,
            PileupMethod, PeakCallingMethod, PCRDuplicateHandling, DataScalingTechnique,
        )
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    return {
        "assays": {
            a.clean_name: {
                "full_name": a.value,
                "peak_calling": a in AssaysWithPeakCalling,
                "spikein": a in AssaysWithSpikein,
                "heatmaps": a in AssaysWithHeatmaps,
                "ip_required": a in Assay.ip_assays(),
            }
            for a in Assay
            if a != Assay.MULTIOMICS
        },
        "pileup_methods": [m.value for m in PileupMethod],
        "peak_calling_methods": [m.value for m in PeakCallingMethod],
        "pcr_duplicate_handling": [m.value for m in PCRDuplicateHandling],
        "scaling_techniques": [m.value for m in DataScalingTechnique],
    }


@mcp.tool(
    description=(
        "List all genome configurations registered in SeqNado for a given assay. "
        "If the needed genome is not listed, run seqnado_build_genome to download "
        "and register it. Registered genomes are stored at "
        "~/.config/seqnado/genome_config.json."
    ),
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def seqnado_list_genomes(assay: str = "chip") -> dict[str, Any]:
    """
    Args:
        assay: Assay type to list genomes for. One of: chip, atac, rna, cat,
            meth, snp, mcc, crispr. Different assays may require different genome
            configurations (e.g. RNA-seq needs a STAR index; ChIP needs Bowtie2).
    """
    try:
        from seqnado import Assay
        from seqnado.config.user_input import load_genome_configs
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    assay_enum = Assay.from_clean_name(assay.lower())
    genomes = load_genome_configs(assay_enum)
    return {
        name: {k: str(v) if v is not None else None for k, v in cfg.model_dump().items()}
        for name, cfg in genomes.items()
    }


@mcp.tool(
    description=(
        "SeqNado Step 1: Generate a design CSV from FASTQ file paths. "
        "Parses Illumina-style filenames to extract sample names, replicates, "
        "and read pairs. "
        "IMPORTANT: After generation, edit the CSV directly to rename outputs -- "
        "changing 'sample_id' renames sample directories in all pipeline outputs "
        "without touching the original FASTQ files. For ChIP/CUT&RUN/TAG assays, "
        "changing the 'ip' column renames the antibody label in BigWig and peak "
        "output filenames ({sample_id}_{ip}.*). This is the correct way to clean "
        "up messy sequencer filenames. "
        "Output paths in the pipeline follow seqnado_output/{assay}/{sample_id}/{step}/."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def seqnado_generate_design(
    assay: str,
    fastq_files: list[str],
    output_csv: str,
    ip_to_control: Optional[str] = None,
    group_by: Optional[str] = None,
    deseq2_pattern: Optional[str] = None,
) -> str:
    """
    Args:
        assay: Assay type. One of: chip, atac, rna, cat, meth, snp, mcc, crispr.
            Use seqnado_list_assays to see all options.
        fastq_files: List of FASTQ file paths. Illumina naming convention
            '{sample}_{antibody}_R{1,2}_001.fastq.gz' is parsed automatically
            to extract sample names and read pairing.
        output_csv: Output path for the design CSV (convention: metadata_{assay}.csv
            in the project working directory).
        ip_to_control: Explicit antibody-to-control mapping as comma-separated
            'IP1:ctrl1,IP2:ctrl2' pairs (e.g. 'H3K27ac:Input,H3K4me3:Input').
            Use when multiple controls exist and auto-detection is ambiguous.
        group_by: Metadata column name or regex pattern for grouping samples
            into comparison groups.
        deseq2_pattern: Regex to extract DESeq2 group label from filenames
            (RNA-seq only). Example: '-(WT|KO)-' extracts 'WT' or 'KO'.
            Common terms (control, treated, WT, KO, DMSO, vehicle) are
            auto-detected without this argument.

    Design CSV columns produced:
        sample_id     -- unique sample name; EDIT THIS to rename all pipeline outputs
        fastq_1       -- R1 FASTQ path (absolute)
        fastq_2       -- R2 FASTQ path (absolute)
        ip            -- antibody / IP target (ChIP/CAT/MCC); EDIT to rename in outputs
        control       -- control sample name (IP assays only)
        scaling_group -- normalisation group (default: 'default')
        condition     -- biological condition (optional)
        group         -- DESeq2 comparison group (RNA-seq)
        deseq2        -- 0=reference, 1=treatment (RNA-seq DESeq2)
    """
    try:
        from seqnado import Assay  # noqa: F401 — import check only
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    args = [
        "seqnado", "design", assay,
        "--output", output_csv,
        "--no-interactive",
        "--accept-all-defaults",
    ] + fastq_files
    if ip_to_control:
        args += ["--ip-to-control", ip_to_control]
    if group_by:
        args += ["--group-by", group_by]
    if deseq2_pattern:
        args += ["--deseq2-pattern", deseq2_pattern]
    return _run(args)


@mcp.tool(
    description=(
        "SeqNado Step 2: Generate a workflow config YAML non-interactively. "
        "This wraps the documented CLI path: "
        "`seqnado config ASSAY --no-interactive --no-make-dirs --render-options -o OUTPUT`. "
        "Use this instead of plain `seqnado config`, because MCP agents cannot "
        "answer terminal prompts. The generated YAML uses SeqNado defaults and "
        "the first registered compatible genome; review and edit the YAML before "
        "running the pipeline."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def seqnado_generate_config(
    assay: str,
    output_yaml: str,
) -> str:
    """
    Args:
        assay: Assay type. One of: chip, atac, rna, cat, meth, snp, mcc, crispr.
        output_yaml: Output path for the config YAML. Convention: config_{assay}.yaml
            in the project working directory.
    """
    try:
        from seqnado import Assay  # noqa: F401
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    assay_clean = assay.lower()
    if assay_clean in {"mcc", "multiomics"}:
        raise ValueError(
            f"SeqNado non-interactive config generation does not support '{assay}'. "
            "Run the interactive CLI outside MCP or create/edit the YAML manually."
        )

    args = [
        "seqnado", "config", assay_clean,
        "--no-interactive",
        "--no-make-dirs",
        "--render-options",
        "-o", output_yaml,
    ]
    result = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if result.returncode != 0:
        raise RuntimeError(
            f"seqnado config failed (exit {result.returncode}):\n"
            f"STDOUT:\n{result.stdout[-3000:]}\n"
            f"STDERR:\n{result.stderr[-3000:]}"
        )

    output_path = Path(output_yaml)
    if not output_path.exists():
        raise RuntimeError(
            "seqnado config exited successfully but did not create "
            f"the expected file: {output_yaml}"
        )

    messages = [f"Config written to {output_yaml} using non-interactive SeqNado defaults."]
    if result.stdout.strip():
        messages.append(f"stdout:\n{result.stdout.strip()[-1000:]}")
    if result.stderr.strip():
        messages.append(f"stderr:\n{result.stderr.strip()[-1000:]}")
    return "\n\n".join(messages)


@mcp.tool(
    description=(
        "SeqNado Step 3: Run (or dry-run) a SeqNado Snakemake pipeline. "
        "ALWAYS call with dry_run=True first to preview the job graph and validate "
        "inputs before committing to a full run. "
        "The pipeline reads metadata_{assay}.csv and config_{assay}.yaml from "
        "working_dir and writes all outputs to seqnado_output/ there. "
        "Execution profiles: 'le' (local+conda envs, default), "
        "'lc' (local+containers), 'ls' (local+Singularity), "
        "'ss' (SLURM+Singularity for HPC), 't' (testing). "
        "Pass ['--unlock'] in extra_snakemake_args if the pipeline is locked "
        "from a previous interrupted run."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def seqnado_run_pipeline(
    assay: str,
    config_yaml: str,
    working_dir: str,
    cores: int = 4,
    dry_run: bool = True,
    targets: Optional[list[str]] = None,
    profile: Optional[str] = None,
    extra_snakemake_args: Optional[list[str]] = None,
) -> str:
    """
    Args:
        assay: Assay type. One of: chip, atac, rna, cat, meth, snp, mcc, crispr.
        config_yaml: Path to the YAML generated by seqnado_generate_config.
            Review and edit it before passing here.
        working_dir: Project directory that contains the design CSV
            (metadata_{assay}.csv) and where seqnado_output/ will be created.
        cores: CPU cores for local execution. Ignored by SLURM profiles ('ss')
            which schedule jobs via the cluster.
        dry_run: If True (default), preview the Snakemake job graph without
            executing any steps. Always run with True first, then set False
            to execute after reviewing the plan.
        targets: List of specific Snakemake rule names or output file paths to
            run, limiting execution to those targets only. None runs all rules.
        profile: Snakemake execution profile. 'le' = local+conda (default),
            'lc' = local+containers, 'ls' = local+Singularity,
            'ss' = SLURM+Singularity (HPC), 't' = testing preset.
        extra_snakemake_args: Additional flags passed verbatim to Snakemake.
            Common examples: ['--unlock'] to release a locked directory,
            ['--rerun-incomplete'] to retry unfinished jobs,
            ['--forceall'] to re-run all steps regardless of completion status.
    """
    try:
        from seqnado import Assay  # noqa: F401
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    args = [
        "seqnado", assay,
        "--configfile", config_yaml,
        "--cores", str(cores),
        "--directory", working_dir,
    ]
    if dry_run:
        args.append("--dry-run")
    if profile:
        args += ["--profile", profile]
    if targets:
        args += targets
    if extra_snakemake_args:
        args += extra_snakemake_args

    result = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=working_dir)
    if result.returncode != 0:
        raise RuntimeError(
            f"SeqNado failed (exit {result.returncode}):\n"
            f"STDOUT:\n{result.stdout[-3000:]}\n"
            f"STDERR:\n{result.stderr[-3000:]}"
        )
    return result.stdout.strip() or "Pipeline completed successfully."


@mcp.tool(
    description=(
        "Check the completion status of a SeqNado pipeline run. "
        "Inspects seqnado_output/ for BAMs, BigWigs, peaks, QC reports, and trackhubs."
    ),
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def seqnado_pipeline_status(working_dir: str) -> dict[str, Any]:
    """
    Args:
        working_dir: Project directory where the pipeline was run. Inspects
            the seqnado_output/ subdirectory for completed output files.
    """
    output_dir = Path(working_dir) / "seqnado_output"
    if not output_dir.exists():
        return {"status": "not_started", "output_dir": str(output_dir)}

    checks = {
        "bams": list(output_dir.glob("**/*.bam")),
        "bigwigs": list(output_dir.glob("**/*.bw")),
        "peaks": list(output_dir.glob("**/*.bed")) + list(output_dir.glob("**/*.narrowPeak")),
        "qc_multiqc": list(output_dir.glob("**/multiqc_report.html")),
        "hub": list((output_dir / "hub").glob("hub.txt")) if (output_dir / "hub").exists() else [],
        "logs": (
            list((Path(working_dir) / ".snakemake" / "log").glob("*.log"))
            if (Path(working_dir) / ".snakemake" / "log").exists() else []
        ),
    }
    steps = {
        k: {"count": len(v), "files": [f.name for f in v[:10]]}
        for k, v in checks.items()
    }
    total = sum(s["count"] for s in steps.values())
    return {
        "output_dir": str(output_dir),
        "status": "completed" if total > 0 else "empty",
        "steps": steps,
    }


@mcp.tool(
    description="Validate a SeqNado design CSV against the schema for the given assay.",
    annotations={"readOnlyHint": True, "destructiveHint": False},
)
def seqnado_validate_design(design_csv: str, assay: str) -> dict[str, Any]:
    """
    Args:
        design_csv: Path to the design CSV generated by seqnado_generate_design.
        assay: Assay type the design was created for (chip, atac, rna, etc.).
            Used to determine which columns are required (e.g. ip/control for
            IP-based assays like chip, cat).
    """
    try:
        import pandas as pd
        from seqnado import Assay
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    assay_enum = Assay.from_clean_name(assay.lower())
    df = pd.read_csv(design_csv)
    errors: list[str] = []
    required = ["sample_id", "fastq_1", "fastq_2"]
    if assay_enum in Assay.ip_assays():
        required += ["ip", "control"]
    for col in required:
        if col not in df.columns:
            errors.append(f"Missing required column: '{col}'")
    for col in ["fastq_1", "fastq_2"]:
        if col in df.columns:
            missing = [str(p) for p in df[col] if not Path(str(p)).exists()]
            if missing:
                errors.append(f"Missing FASTQ files in '{col}': {missing[:5]}")
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "columns": list(df.columns),
        "n_samples": len(df),
        "samples": df["sample_id"].tolist() if "sample_id" in df.columns else [],
    }


@mcp.tool(
    description=(
        "Download public FASTQ files from GEO/SRA using an ENA metadata TSV. "
        "Obtain the TSV from the ENA Browser: search by project accession "
        "(e.g. PRJNA1234567 or ERP123456) then click 'Download report' as TSV. "
        "Downloaded files are named '{library_name}-{sample_title}_R1.fastq.gz' "
        "(paired-end) or '{library_name}-{sample_title}.fastq.gz' (single-end). "
        "Optionally auto-generates a SeqNado design CSV after download. "
        "Requires sra-tools (prefetch + fasterq-dump) in PATH. "
        "Always use dry_run=True first to preview the download plan."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def seqnado_download(
    metadata_tsv: str,
    output_dir: str = "fastqs",
    assay: Optional[str] = None,
    design_output: Optional[str] = None,
    cores: int = 4,
    preset: str = "le",
    dry_run: bool = True,
) -> str:
    """
    Args:
        metadata_tsv: Path to an ENA file report TSV. Required columns:
            'run_accession' (e.g. SRR123456), 'sample_title' (sample name),
            'library_name' (e.g. GSM identifier), 'library_layout' (PAIRED or SINGLE).
            Download from ENA Browser: search project accession -> Download report -> TSV.
        output_dir: Directory where FASTQ files will be written. Created if it
            does not exist. Defaults to 'fastqs'.
        assay: If provided, auto-generates a SeqNado design CSV after download.
            One of: chip, atac, rna, cat, meth, snp, mcc, crispr.
        design_output: Output path for the auto-generated design CSV.
            Defaults to 'metadata_{assay}.csv' in the current directory.
        cores: Number of parallel download jobs (runs prefetch + fasterq-dump).
        preset: Snakemake execution profile. 'le' = local+conda (default),
            'ls' = local+Singularity, 'ss' = SLURM+Singularity (HPC).
        dry_run: If True (default), preview the download plan without fetching
            any files. Review before setting False.
    """
    try:
        from seqnado import Assay  # noqa: F401
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    args = [
        "seqnado", "download",
        metadata_tsv,
        "--outdir", output_dir,
        "--cores", str(cores),
        "--preset", preset,
    ]
    if assay:
        args += ["--assay", assay]
    if design_output:
        args += ["--design-output", design_output]
    if dry_run:
        args.append("--dry-run")

    result = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if result.returncode != 0:
        raise RuntimeError(
            f"seqnado download failed (exit {result.returncode}):\n"
            f"STDOUT:\n{result.stdout[-3000:]}\n"
            f"STDERR:\n{result.stderr[-3000:]}"
        )
    return result.stdout.strip() or "Download completed."


@mcp.tool(
    description=(
        "Download a reference genome from UCSC and build all required indices: "
        "Bowtie2, STAR, samtools FAI, chromosome sizes, ENCODE blacklist, RefSeq GTF. "
        "On completion the genome is automatically registered at "
        "~/.config/seqnado/genome_config.json and immediately available via "
        "seqnado_list_genomes. Multiple genomes and spike-in composite builds are "
        "supported in a single call. STAR indexing requires at least 8 GB RAM. "
        "Always use dry_run=True first to preview the build DAG."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": False},
)
def seqnado_build_genome(
    genome_names: list[str],
    output_dir: str,
    spikein: Optional[str] = None,
    cores: int = 4,
    preset: str = "le",
    dry_run: bool = True,
) -> str:
    """
    Args:
        genome_names: List of UCSC genome assembly identifiers to download and
            build. Examples: ['hg38'], ['hg38', 'mm39'], ['hg38', 'mm39', 'dm6'].
        output_dir: Directory where genome files will be written. The path is
            registered in ~/.config/seqnado/genome_config.json after a successful
            build so seqnado pipelines can find it automatically.
        spikein: Optional spike-in genome name to build a composite combined
            index alongside the primary genome (e.g. 'dm6' for Drosophila
            spike-in normalisation). Must be a valid UCSC genome name.
        cores: CPU cores for parallel index building. STAR genome generation
            requires at least 8 GB RAM; scale cores to available memory.
        preset: Snakemake execution profile. 'le' = local+conda (default),
            'ls' = local+Singularity, 'ss' = SLURM+Singularity (HPC).
        dry_run: If True (default), preview the build DAG without downloading
            or indexing anything. Review the plan before setting False.
    """
    try:
        from seqnado import Assay  # noqa: F401
    except ImportError:
        raise RuntimeError(_install_hint("seqnado", "seqnado"))

    args = [
        "seqnado", "genomes", "build",
        "--name", ",".join(genome_names),
        "--outdir", output_dir,
        "--cores", str(cores),
        "--preset", preset,
    ]
    if spikein:
        args += ["--spikein", spikein]
    if dry_run:
        args.append("--dry-run")

    result = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if result.returncode != 0:
        raise RuntimeError(
            f"seqnado genomes build failed (exit {result.returncode}):\n"
            f"STDOUT:\n{result.stdout[-3000:]}\n"
            f"STDERR:\n{result.stderr[-3000:]}"
        )
    return result.stdout.strip() or f"Genome build completed for {genome_names}."


# ─── Entry point ─────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Run the nadoverse MCP server.")
    parser.add_argument(
        "--transport", choices=("stdio", "http", "streamable-http"),
        default=os.getenv("MCP_TRANSPORT", "stdio"),
        help="MCP transport (default: stdio). HTTP listens on loopback only.",
    )
    parser.add_argument("--port", type=int, help="HTTP port (default: PORT or 8080).")
    args = parser.parse_args()
    if args.transport not in {"stdio", "http", "streamable-http"}:
        parser.error("MCP_TRANSPORT must be stdio, http, or streamable-http")

    # An MCP client may start the server by absolute path without activating its venv.
    interpreter_bin = str(Path(sys.executable).parent)
    os.environ["PATH"] = os.pathsep.join([interpreter_bin, os.environ.get("PATH", os.defpath)])
    if args.transport != "stdio":
        try:
            port = args.port if args.port is not None else int(os.getenv("PORT", "8080"))
        except ValueError:
            parser.error("PORT must be an integer")
        if not 1 <= port <= 65535:
            parser.error("HTTP port must be between 1 and 65535")
        mcp.run(
            transport="streamable-http",
            host="127.0.0.1",
            port=port,
            path="/mcp",
            show_banner=False,
        )
    else:
        mcp.run(transport="stdio", show_banner=False)


if __name__ == "__main__":
    main()
