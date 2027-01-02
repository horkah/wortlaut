# Tech-Note: NVIDIA-Treiber auf 580 oder neuer

Anleitung für den Wirt, Stand 01.01.2027: Debian 13 (Kernel 6.12), RTX 2080 Ti,
Treiber 550.163.01 aus Debian. Paketnamen und Versionen sind gegen den
Paketindex von NVIDIA geprüft, das Entfernen mit `apt-get -s` simuliert;
ausgeführt ist das Upgrade nicht.

## Wann es nötig ist

Erst für ein torch mit CUDA 13. Der Trainer braucht es nicht: Er rechnet mit
`torch 2.10.0+cu128`, und für CUDA 12.x genügt jeder Treiber ab 525, auch wenn
er selbst eine kleinere 12er-Version nennt.

| | CUDA | Treiber |
|---|---|---|
| Trainerabbild, `torch 2.10.0+cu128` | 12.8 | 550 genügt |
| Treiber 550.163.01 | bis 12.4 | - |
| torch mit CUDA 13.x, etwa 2.16.0 | 13.x | 580 oder neuer |

Mit zu altem Treiber meldet torch `The NVIDIA driver on your system is too old
(found version 12040)`; 12040 steht für CUDA 12.4.

## Welcher Zweig

**595**, aus dem Repo von NVIDIA:

- Debian 13 führt nur 550, auch in den Backports.
- Das NVIDIA-Repo für Debian 13 beginnt bei 590. Den Zweig 580 gibt es dort
  nur für Debian 12.
- 595 ist der Zweig zu CUDA 13.2. Die offenen Kernelmodule unterstützen Turing,
  also auch die RTX 2080 Ti.

## Vorher

- Einen Snapshot der VM anlegen. Er ist der Weg zurück.
- Den Neustart einplanen: Er trifft alle Container des Wirts.
- Warten, bis kein Training rechnet, dann den Trainer stoppen. Wartende
  Aufträge bleiben erhalten:

```bash
docker compose --profile training stop training
```

## Durchführen

**1. Repo einrichten und auf 595 festlegen**

```bash
cd /tmp
wget https://developer.download.nvidia.com/compute/cuda/repos/debian13/x86_64/cuda-keyring_1.1-1_all.deb
echo "d0d4ef986a44400f9db33c600ef33a985175e7cc63d805a10e1839c7a1e78f5f  cuda-keyring_1.1-1_all.deb" | sha256sum -c
sudo dpkg -i cuda-keyring_1.1-1_all.deb
sudo apt update
sudo apt install nvidia-driver-pinning-595
```

**2. Debians Treiber entfernen**

```bash
sudo apt purge nvidia-driver nvidia-driver-bin nvidia-driver-libs nvidia-kernel-dkms \
  nvidia-kernel-support nvidia-smi nvidia-settings nvidia-persistenced libcuda1 \
  libnvidia-ml1 xserver-xorg-video-nvidia nvidia-alternative
grep -rn '^install nvidia' /etc/modprobe.d
```

`apt` nennt 24 Pakete, alle vom Treiber; `nvidia-container-toolkit` darf nicht
darunter sein. `grep` darf nichts finden: Debians Regeln leiten `nvidia` auf
`nvidia-current` um, und so heißt das Modul von NVIDIA nicht.

**3. Treiber installieren** - ohne Desktop-Teile, mit offenen Kernelmodulen:

```bash
sudo apt -V install nvidia-driver-cuda nvidia-kernel-open-dkms
sudo dkms status
```

`dkms status` muss `nvidia/595…` für den laufenden Kernel (`uname -r`) als
`installed` zeigen. Erst dann:

```bash
sudo reboot
```

## Prüfen

```bash
nvidia-smi
docker compose --profile training run --rm --no-deps training \
  python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
docker compose --profile training up -d training
```

`nvidia-smi` zeigt 595 und CUDA 13.2, die zweite Zeile `2.10.0+cu128 True`: Das
Trainerabbild läuft unter dem neuen Treiber unverändert weiter.

## Danach: ein neueres torch

Der Treiber allein genügt dafür nicht: CTranslate2 braucht CUDA 12 und fände
neben einem torch mit CUDA 13 kein cuBLAS mehr. Deshalb ist torch in
`pyproject.toml` (Gruppe `training`) gedeckelt; die genaue Version steht in
`uv.lock`. Erst wenn CTranslate2 mit CUDA 13 rechnet, die Obergrenze anheben,
dann:

```bash
uv lock --upgrade-package torch
docker compose --profile training build training
```

Es bleibt eine eigene Entscheidung, denn Läufe mit verschiedenen torch-Versionen
sind nur bedingt vergleichbar. Welche Versionen ein Lauf benutzt, steht im
Register unter `umgebung`.

## Quellen

- [Driver Installation Guide, Debian](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/debian.html) -
  Repo, Pinning, Installation. Das Entfernen der Debian-Pakete steht dort nicht.
- [CUDA 13.2, Release Notes](https://docs.nvidia.com/cuda/archive/13.2.0/cuda-toolkit-release-notes/index.html) -
  Treiber je CUDA-Version
