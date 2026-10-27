#pragma once
#include "recomp_launcher.h"
typedef struct { int widescreen, width; } OracleModSettings;
const OracleModSettings *oracle_mod_settings(void);
const RecompLauncherCModProvider *oracle_mod_provider(const char *exe_dir);
