# Cost allocation tags. Bound to the project, so every resource in it inherits
# them, including those that take no labels (App Engine, Firestore), and every
# line of the billing export carries them. Labels (var.labels, set by the
# provider) only cover resources that support them.

resource "google_tags_tag_key" "this" {
  for_each   = var.labels
  parent     = "projects/${var.project_id}"
  short_name = each.key
  depends_on = [google_project_service.this]
}

resource "google_tags_tag_value" "this" {
  for_each   = var.labels
  parent     = google_tags_tag_key.this[each.key].id
  short_name = each.value
}

resource "google_tags_tag_binding" "project" {
  for_each  = var.labels
  parent    = "//cloudresourcemanager.googleapis.com/projects/${data.google_project.this.number}"
  tag_value = google_tags_tag_value.this[each.key].id
}
