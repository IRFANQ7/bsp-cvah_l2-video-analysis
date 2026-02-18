#!/bin/bash

CONDA_SH="/home/bsp/miniconda3/etc/profile.d/conda.sh"

# 1st script
gnome-terminal -- bash -c "source $CONDA_SH; conda activate bsp; cd /data1/Bsp_Video_Analysis && python iba_push_influx.py; exec bash"

# 2nd script
gnome-terminal -- bash -c "source $CONDA_SH; conda activate bsp; cd /data1/Bsp_Video_Analysis && python cvah_l2.py --profile 10mm --model_weights 10mm_weights --serial 700011121343; exec bash"

# 3rd script
gnome-terminal -- bash -c "source $CONDA_SH; conda activate bsp; cd /data1/Bsp_Video_Analysis/Stand16 && python stand_16.py --profile 10mm --model_weights 10mm_weights --serial 700011925436; exec bash"
