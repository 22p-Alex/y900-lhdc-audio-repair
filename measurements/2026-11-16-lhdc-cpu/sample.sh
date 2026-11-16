#!/system/bin/sh
D=/data/local/tmp/y900_cpu_lhdc_pid.tsv
: > "$D"
probe=/data/local/tmp/y900_audio_probe.output
CLASSPATH=/data/local/tmp/y900_audio_probe.dex timeout 50 app_process /system/bin audioprobe.AudioProbe \
  --rate 48000 --bits 16 --seconds 35 --amplitude 0.05 > "$probe" 2>&1 &
pp=$!
sleep 4
sample() {
  phase=$1
  t=$(date +%s)
  set -- $(awk '/^cpu /{print $2+$3+$4+$7+$8+$9, $5+$6}' /proc/stat)
  for p in audioserver audiohalservice.qti com.android.bluetooth; do
    pid=$(pidof "$p")
    if [ -n "$pid" ]; then
      ticks=$(awk '{print $14+$15}' /proc/$pid/stat 2>/dev/null || echo NA)
    else
      pid=none; ticks=NA
    fi
    echo -e "${t}\t${phase}\t${p}\t${pid}\t${ticks}\t${1}\t${2}" >> "$D"
  done
}
i=0
while [ "$i" -lt 45 ]; do
  phase=idle; [ "$i" -ge 6 ] && [ "$i" -lt 41 ] && phase=playback
  sample "$phase"
  i=$((i+1)); sleep 1
done
wait "$pp"
printf 'probe: '; tail -1 "$probe"
