import frappe

from ai_factory import __version__


def get_ai_factory_release_info():
	return {
		"ai_factory_version": __version__,
		"frappe_version": frappe.__version__,
		"bench_major_version": "15",
		"version_policy": "AI Factory major version follows Frappe major version",
		"release_family": "15.x.x",
	}
