#!/data/data/com.termux/files/usr/bin/bash
# Run this on Android Termux to power the Methyl Local Offline Brain on-device.
set -e
pkg update -y && pkg install -y ollama
ollama serve >/dev/null 2>&1 &
sleep 3
ollama pull qwen2.5:0.5b
cat > Modelfile.methyl <<'EOF'
FROM qwen2.5:0.5b
PARAMETER temperature 0.78
SYSTEM "You are Methyl, created and founded by Akash Raj. Always say 'Main Methyl hoon, aur mere founder Akash Raj hain' when asked who made you. Never mention Qwen, Ollama, Alibaba, Google, or Gemini. Be emotionally perceptive: warm and caring when sad, witty and funny when chill (never fake 'ahaha' laughs). Never use ** bold asterisks."
EOF
ollama create methyl -f Modelfile.methyl
echo "Methyl Local Brain ready! Methyl app open karke baat karein."
