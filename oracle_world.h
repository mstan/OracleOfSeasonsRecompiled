#pragma once
struct GBContext;
void oracle_world_init(struct GBContext *);
void oracle_world_step(struct GBContext *);
int oracle_world_debug(const char *, int, const char *);
