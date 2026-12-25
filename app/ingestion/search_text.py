"""Build the text that keyword search looks through."""

from app.domain.artifact import Artifact
from app.ingestion.normalization import clean_list


def build_search_text(artifact: Artifact) -> str:
    """Join the artifact's meaningful metadata, one value per line.

    The order is fixed, so the same artifact always gives the same text. Unknown
    values and exact repeats are skipped.
    """
    return "\n".join(
        clean_list(
            [
                artifact.title,
                artifact.description,
                artifact.artifact_type,
                *artifact.motifs,
                artifact.civilization,
                artifact.period,
                artifact.material_raw,
                *artifact.materials,
            ]
        )
    )
