# Maintainer: Cecìl <placeholder@example.com>
# AUR package for the `sparks` Luminara worldbuilding CLI.
# Builds from the git repo; the .py library lands in /usr/share/sparks and the
# `sparks` wrapper in /usr/bin.
_gitname=sparks
pkgname=sparks-git
pkgver=r0.1.0
pkgrel=1
pkgdesc="Luminara worldbuilding CLI: AZGAAR map/Discord capture, AI prose, map commit"
arch=('any')
url="https://github.com/daemonAthena/sparks"
license=('MIT')
depends=('python')
makedepends=('git')
optdepends=(
  'discordchatexporter-cli: Discord note capture'
  'hermes: AI description inference via the loregen profile'
)
source=("${_gitname}::git+${url}")
sha256sums=('SKIP')

pkgver() {
  cd "$srcdir/${_gitname}"
  printf "r%s.%s" "$(git rev-list --count HEAD)" "$(git rev-parse --short HEAD)"
}

package() {
  cd "$srcdir/${_gitname}"
  install -Dm755 bin/sparks "$pkgdir/usr/bin/sparks"
  install -Dm644 src/spark_watch.py src/discord_watch.py src/discord_scrape.py \
    src/infer.py src/map_commit.py src/promote.py src/spark_new.py \
    -t "$pkgdir/usr/share/sparks/"
  install -Dm644 voices/historian.md "$pkgdir/usr/share/sparks/voices/historian.md"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
