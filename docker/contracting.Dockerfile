FROM python:3.11.9-bullseye

# Debian 11 (bullseye) is end-of-life: its packages now live on archive.debian.org
RUN sed -i "s|http://deb.debian.org|http://archive.debian.org|g" /etc/apt/sources.list \
    && echo "Acquire::Check-Valid-Until \"false\";" > /etc/apt/apt.conf.d/99archive

RUN apt-get update && apt-get install -y \
    git \
    libhdf5-dev

WORKDIR /usr/src/app

RUN pip install pytest
RUN pip install parameterized

# Here we install the dependencies for contracting and later overwrite this folder with the mounted folder
COPY ./xian-contracting ./xian-contracting
RUN pip install -e ./xian-contracting
# xian-py was removed from PyPI; install it from GitHub (pinned)
RUN pip install "xian-py @ git+https://github.com/xian-network/xian-py.git@2acfcfaaf771354d4f387e89aa26f94e790f81fe"

CMD ["tail", "-f", "/dev/null"]
