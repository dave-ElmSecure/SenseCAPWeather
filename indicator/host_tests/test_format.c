// Host-side unit tests for the Indicator's pure-maths modules —
// main/format/{astronomy,derived,wind_rose,day_records,i18n}.c — compiled with
// the host's C compiler, no ESP-IDF needed (run host_tests/run.sh).
// Reference values match the other platforms' suites: USNO sunrise/sunset
// for Seattle, published 2024 full/new moon times, NWS heat-index and
// wind-chill charts, FAO-56 example 8.
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "format/astronomy.h"
#include "format/derived.h"
#include "format/wind_rose.h"
#include "format/day_records.h"
#include "format/i18n.h"
#define NEAR(a,b,d) do{ if(fabs((double)(a)-(double)(b))>(d)){printf("FAIL %s:%d %g vs %g\n",__FILE__,__LINE__,(double)(a),(double)(b));fails++;} }while(0)
#define OK(c) do{ if(!(c)){printf("FAIL %s:%d %s\n",__FILE__,__LINE__,#c);fails++;} }while(0)
// Failed checks so far.
int fails=0;
// Minutes after local midnight of a real timestamp, for a UTC offset.
static double mins(time_t t,long off){ long long l=(long long)t+off; return (double)(((l%86400)+86400)%86400)/60.0; }
// The printf conversion specifiers in `s`, in order, written into `out`
// separated by spaces ("%%" is skipped). Used to check every translation
// keeps its English key's arguments.
static void specifiers(const char *s, char *out, size_t size){
  size_t n=0; out[0]=0;
  for(const char *p=s; *p; p++){
    if(*p!='%') continue;
    if(p[1]=='%'){ p++; continue; }
    const char *q=p+1; while(*q && !strchr("sdifuxXc",*q)) q++;
    n+=(size_t)snprintf(out+n,size-n,"%.*s ",(int)(q-p+1),p); p=q;
  }
}
int main(void){
  // Seattle 2026-06-21, PDT (-7h): sunrise 5:11, sunset 21:11
  long pdt=-7*3600; time_t noon=1782068400; // 2026-06-21 12:00 PDT = 19:00Z
  astronomy_day_summary_t s; astronomy_summary(47.6062,-122.3321,noon,pdt,&s);
  OK(s.sun.has_rise&&s.sun.has_set); NEAR(mins(s.sun.rise,pdt),311,3); NEAR(mins(s.sun.set,pdt),1271,3);
  astronomy_summary(78.2,15.6,1782043200,0,&s); OK(s.sun.up_all_day); OK(s.day_length_s==86400);
  astronomy_summary(78.2,15.6,1797854400,0,&s); OK(s.sun.down_all_day); OK(s.has_day_length&&s.day_length_s==0);
  astronomy_moon_phase_t p=astronomy_moon_phase(1713916140); OK(strcmp(p.name,"Full Moon")==0); OK(p.illumination>0.99);
  p=astronomy_moon_phase(1712600460); OK(strcmp(p.name,"New Moon")==0);
  NEAR(astronomy_next_phase(1712707200,180),1713916140,3600);
  astronomy_summary(47.6062,-122.3321,1713898800,pdt,&s); OK(s.moon.has_rise); NEAR((double)s.moon.rise-(double)s.sun.set,0,3600);
  double v; OK(derived_heat_index_c(32.22,70,&v)); NEAR(v*9/5+32,106,1); OK(!derived_heat_index_c(25,90,&v));
  OK(derived_wind_chill_c(-6.67,15/2.236936,&v)); NEAR(v*9/5+32,6,1); OK(!derived_wind_chill_c(12,10,&v)); OK(!derived_wind_chill_c(0,1,&v));
  double h,c; derived_degree_days(5,15,&h,&c); NEAR(h,8.333,0.01); NEAR(c,0,0);
  NEAR(derived_extraterrestrial_radiation(-20,246),32.2,0.1); NEAR(derived_extraterrestrial_radiation(80,355),0,0);
  NEAR(derived_hargreaves_et0(14.8,26.6,45.72,196),5.0,0.1);
  wind_rose_t r; wind_rose_init(&r); wind_rose_add(&r,11.24,1); wind_rose_add(&r,11.25,3); wind_rose_add(&r,359,9); wind_rose_add(&r,180,0.2);
  OK(r.total==4&&r.calm==1&&r.counts[0][0]==1&&r.counts[0][4]==1&&r.counts[1][1]==1); OK(wind_rose_prevailing_sector(&r)==0);
  sensecap_history_point_t dir[]={{1700000000,90},{1700000300,270}}, spd[]={{1700000010,5},{1700000150,5},{1700000290,5}};
  wind_rose_from_series(dir,2,spd,3,&r); OK(r.total==2); OK(r.counts[4][2]==1&&r.counts[12][2]==1);
  wind_rose_init(&r); wind_rose_add(&r,90,0.1); OK(wind_rose_prevailing_sector(&r)==-1);
  time_t st=1700000000, en=st+86400; day_record_t d={0};
  sensecap_history_point_t t[]={{st-3600,40},{st+3600,10},{st+5*3600,20}}, g[]={{st+7200,7.5}}, rn[]={{st+3600,5},{st+7200,7},{st+10800,0},{st+14400,1.5}};
  day_records_add_series(&d,"4097",t,3,st,en); day_records_add_series(&d,"4191",g,1,st,en); day_records_add_series(&d,"4213",rn,4,st,en);
  NEAR(d.tmax,20,0); NEAR(d.tmin,10,0); NEAR(d.gust,7.5,0); NEAR(d.rain,3.5,1e-6); OK(d.flags==7);
  OK(day_records_day_number(day_records_day_start(20000,pdt),pdt)==20000); OK(day_records_day_number(day_records_day_start(20000,pdt)-1,pdt)==19999);
  // 2026-10-31 = day 20757
  day_record_t days[]={{20757,30,-5,20,12,7},{20758,15,5,10,0,7},{20759,12,2,25,3,7},{20760,0,0,0,0,0}};
  station_records_t sr; day_records_compute(days,4,20759,&sr);
  OK(sr.high.valid&&sr.high.value==30&&sr.high.day==20757); OK(sr.low.value==-5); OK(sr.gust.value==25&&sr.gust.day==20759);
  OK(sr.wettest.value==12); OK(sr.day_count==3&&sr.since_day==20757);
  NEAR(sr.month_heating,(DERIVED_DEGREE_DAY_BASE_C-10)+(DERIVED_DEGREE_DAY_BASE_C-7),1e-5);
  char buf[32]; day_records_format_day(20757,20759,buf,sizeof buf); OK(strcmp(buf,"Oct 31")==0); day_records_format_day(20000,20759,buf,sizeof buf); OK(strcmp(buf,"Oct 4, 2024")==0);
  // i18n: language tags, lookups, the table's order and specifiers, dates.
  OK(i18n_lang_from_tag("fr-CA")==I18N_FR); OK(i18n_lang_from_tag("pt-BR")==I18N_PT_BR); OK(i18n_lang_from_tag("pt_br")==I18N_PT_BR);
  OK(i18n_lang_from_tag("pt")==I18N_PT_PT); OK(i18n_lang_from_tag("pt-PT")==I18N_PT_PT); OK(i18n_lang_from_tag("ja")==I18N_EN);
  OK(i18n_lang_from_tag("en-GB")==I18N_EN); OK(i18n_lang_from_tag(NULL)==I18N_EN); OK(i18n_lang_from_tag("deu")==I18N_EN);
  for(int l=0;l<I18N_LANG_COUNT;l++) OK((int)i18n_lang_from_tag(i18n_lang_tag((i18n_lang_t)l))==l);
  for(size_t i=1;i<I18N_STRING_COUNT;i++) OK(strcmp(I18N_STRINGS[i-1].english,I18N_STRINGS[i].english)<0);
  for(size_t i=0;i<I18N_STRING_COUNT;i++){
    char want[64], got[64]; specifiers(I18N_STRINGS[i].english,want,sizeof want);
    for(int l=0;l<I18N_LANG_COUNT-1;l++){ specifiers(I18N_STRINGS[i].text[l],got,sizeof got);
      if(strcmp(want,got)){ printf("FAIL specifiers %s [%d]\n",I18N_STRINGS[i].english,l); fails++; } }
  }
  OK(strcmp(tr("Sunrise"),"Sunrise")==0);
  i18n_set_language(I18N_DE); OK(strcmp(tr("Sunrise"),"Sonnenaufgang")==0); OK(strcmp(tr("Not in the table"),"Not in the table")==0);
  day_records_format_day(20757,20759,buf,sizeof buf); OK(strcmp(buf,"31. Okt.")==0); OK(strcmp(i18n_numeric_date_format(true),"%d.%m.%y")==0);
  i18n_set_language(I18N_NL); OK(strcmp(tr("SW"),"ZW")==0);
  i18n_set_language(I18N_PT_BR); day_records_format_day(20000,20759,buf,sizeof buf); OK(strcmp(buf,"4 de out. de 2024")==0); OK(strcmp(tr("E"),"L")==0);
  i18n_set_language((i18n_lang_t)99); OK(i18n_language()==I18N_EN);
  printf(fails?"%d FAILED\n":"all passed\n",fails); return fails!=0;
}
