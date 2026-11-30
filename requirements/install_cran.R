# R packages from CRAN (+ r-universe for lasR): installs only the missing ones,
# fails if any is still missing afterwards. Used by both backends:
#   pixi:  Rscript -e "<this file>" <packages>   (gdl/backends.py, after the env is built)
#   image: Rscript /opt/geodatalab/install_cran.R $(cat <profile>.cran)   (Dockerfile)
pkgs <- commandArgs(TRUE)
have <- function(p) requireNamespace(p, quietly = TRUE)
miss <- pkgs[!vapply(pkgs, have, logical(1))]
if (length(miss)) {
  message("Installing from CRAN: ", paste(miss, collapse = ", "))
  install.packages(miss, repos = c("https://r-lidar.r-universe.dev", "https://cloud.r-project.org"),
                   Ncpus = parallel::detectCores())
} else message("R packages already installed")
left <- miss[!vapply(miss, have, logical(1))]
if (length(left)) {
  message("Failed: ", paste(left, collapse = ", "))
  quit(status = 1)
}
