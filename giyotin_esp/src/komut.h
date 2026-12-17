#pragma once
#include <cstring>
#include <cstddef>
static bool komutIzinliMi(const char* s) {
  for (const unsigned char* p=(const unsigned char*)s; *p; ++p)
    if (*p < 32 || *p > 126) return false;
  if (!strcmp(s,"IZIN|0") || !strcmp(s,"IZIN|1") || !strcmp(s,"KAYDET") ||
      !strcmp(s,"AYAR?") || !strcmp(s,"VARSAYILAN") || !strcmp(s,"STATUS")) return true;
  if (!strncmp(s,"IZIN|1|wo=",10)) {
    const char* k=s+10; size_t n=strlen(k); if (!n || n>40) return false;
    for (; *k; ++k) if (!((*k>='A'&&*k<='Z')||(*k>='a'&&*k<='z')||(*k>='0'&&*k<='9')||*k=='_'||*k=='-')) return false;
    return true;
  }
  const char* v=nullptr;
  if (!strncmp(s,"UST ",4) || !strncmp(s,"ALT ",4) || !strncmp(s,"HIZ ",4)) v=s+4;
  if (!v || !*v) return false;
  for (; *v; ++v) if (*v<'0'||*v>'9') return false;
  return true;
}
