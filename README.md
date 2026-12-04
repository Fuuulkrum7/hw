# NVDLA Open Source Hardware
---

## NVDLA

The NVIDIA Deep Learning Accelerator (NVDLA) is a free and open architecture that promotes
a standard way to design deep learning inference accelerators. With its modular architecture,
NVDLA is scalable, highly configurable, and designed to simplify integration and portability.
Learn more about NVDLA on the project web page.

<http://nvdla.org/>

## Online Documentation

NVDLA documentation is located [here](http://nvdla.org/contents.html).  Hardware specific 
documentation is located at the following pages.
* [Hardware Architecture](http://nvdla.org/hwarch.html).
* [Integrator's Manual](http://nvdla.org/integration_guide.html).

This README file contains only basic information.

## Directory Structure

This repository contains the RTL, C-model, and testbench code associated with the NVDLA hardware 
release.  In this repository, you will find:

  * vmod/ -- RTL model, including:
    * vmod/nvdla/ -- Verilog implementation of NVDLA
    * vmod/vlibs/ -- library and cell models
    * vmod/rams/ -- behavioral models of RAMs used by NVDLA
  * syn/ -- example synthesis scripts for NVDLA
  * perf/ -- performance estimator spreadsheet for NVDLA
  * verif/ -- trace-player testbench for basic sanity validation
    * verif/traces/ -- sample traces associated with various networks
  * tools -- tools used for building the RTL and running simulation/synthesis/etc.
  * spec -- RTL configuration option settings.

## Generating nv_small RTL on Debian

Use the existing NVDLA generators (`tmake`, `defgen`, `vcp`, `eperl`, and the
bundled `spec/manual/Ordt.jar`). If their dependencies are not installed:

```bash
sudo apt install --no-install-recommends make cpp perl python3 default-jre-headless \
  libyaml-perl libcapture-tiny-perl libxml-simple-perl
```

From the repository root, configure a fresh checkout once, then generate RTL:

```bash
make USE_VM_ENV=1 VM_CPP=cpp VM_PYTHON=python3 VM_USE_DESIGNWARE=0
./tools/bin/tmake -build vmod -projects nv_small
```

If `tree.make` is already configured, skip `make`; use `CPP := cpp`,
`PERL := perl`, `JAVA := java`, `PYTHON := python3`, and `USE_DESIGNWARE := 0`.
The RTL, including CFGROM, is generated under `outdir/nv_small/vmod/`;
the top module is `NV_nvdla`. No additional packages are needed for an
already working RTL generation environment. For simulation and synthesis, see the
[integrator's manual](http://nvdla.org/integration_guide.html).

For output copied from another checkout, append `-opt_m=-B` to the `tmake`
command to force regeneration. Read only the generated RTL; see
[Yosys with read_slang](syn/README.md#yosys-with-read_slang).
