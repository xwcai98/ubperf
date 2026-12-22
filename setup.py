"""Install the dependency-free ubperf command and Python library."""

from setuptools import setup

setup(
    name="ubperf",
    version="1.0.0",
    packages=["ubperf"],
    package_data={"ubperf": ["dashboard.html", "*.js"]},
    python_requires=">=3.8",
    entry_points={"console_scripts": ["ubperf=ubperf.cli:main"]},
)
