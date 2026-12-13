"""Routes that organise documents: pages, details, related documents, collections and saved answers.

None of these need AI, so they also work on the hosted site.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..ai.documents import Point, checked_points
from ..ai.reading import compare_documents, comparison_result
from ..database import get_db
from ..knowledge_schemas import (
    MAX_TAGS, CollectionName, CollectionResponse, ComparisonResponse, DocumentDetailResponse, DocumentDetailUpdate,
    DocumentPart, KnowledgeDocumentResponse, KnowledgeDocumentUpdate, RelatedDocument, SavedAnswerCreate, SavedAnswerResponse,
)
from ..models import CollectionDocument, DocumentCollection, DocumentDetail, KnowledgeDocument, SavedAnswer, User
from ..security import get_current_active_user
from ..services.passages import document_parts, document_passages, related_documents
from .knowledge import get_owned_document


router = APIRouter(prefix="/knowledge", tags=["Knowledge"])


@router.patch("/documents/{document_id}", response_model=KnowledgeDocumentResponse)
def update_document(
    document_id: int, payload: KnowledgeDocumentUpdate,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    document = get_owned_document(document_id, current_user.id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(document, field, value)
    db.commit()
    db.refresh(document)
    return document


@router.get("/documents/{document_id}/parts", response_model=list[DocumentPart])
def read_document_parts(
    document_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """Return the text page by page, so a source can be opened at its page."""
    return document_parts(get_owned_document(document_id, current_user.id, db))


@router.get("/documents/{document_id}/related", response_model=list[RelatedDocument])
def read_related_documents(
    document_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    method, rows = related_documents(db, get_owned_document(document_id, current_user.id, db))
    return [RelatedDocument(document_id=other_id, title=title, method=method) for other_id, title in rows]


@router.get("/documents/{document_id}/compare/{other_id}", response_model=ComparisonResponse)
def read_comparison(
    document_id: int, other_id: int,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    try:
        comparison, rows = compare_documents(db, current_user.id, document_id, other_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail="Choose two of your documents") from error
    return comparison_result(comparison, rows[document_id].title, rows[other_id].title)


# Details


@router.get("/documents/{document_id}/details", response_model=list[DocumentDetailResponse])
def list_details(
    document_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    document = get_owned_document(document_id, current_user.id, db)
    return list(db.scalars(select(DocumentDetail).where(
        DocumentDetail.document_id == document.id, DocumentDetail.user_id == current_user.id,
        DocumentDetail.status != "dismissed",
    ).order_by(DocumentDetail.id)).all())


@router.patch("/details/{detail_id}", response_model=DocumentDetailResponse)
def update_detail(
    detail_id: int, payload: DocumentDetailUpdate,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    detail = db.scalar(select(DocumentDetail).where(
        DocumentDetail.id == detail_id, DocumentDetail.user_id == current_user.id,
    ))
    if detail is None:
        raise HTTPException(status_code=404, detail="Document detail not found")
    if "due_date" in payload.model_fields_set:
        if detail.kind != "deadline":
            raise HTTPException(status_code=422, detail="Only a deadline has a due date")
        detail.due_date = payload.due_date
    if payload.status:
        detail.status = payload.status
    if detail.kind == "deadline" and detail.status == "accepted" and detail.due_date is None:
        raise HTTPException(status_code=422, detail="Choose the date of this deadline first")
    if detail.kind == "tag" and payload.status == "accepted":
        # Locked, so two tags accepted together are both kept.
        document = db.scalar(select(KnowledgeDocument).where(
            KnowledgeDocument.id == detail.document_id, KnowledgeDocument.user_id == current_user.id,
        ).with_for_update())
        if detail.value not in document.tags:
            if len(document.tags) >= MAX_TAGS:
                raise HTTPException(status_code=409, detail=f"A document can have {MAX_TAGS} tags. Remove one first")
            document.tags = [*document.tags, detail.value]
    db.commit()
    db.refresh(detail)
    return detail


# Collections


def _owned_collection(collection_id: int, user_id: int, db: Session) -> DocumentCollection:
    collection = db.scalar(select(DocumentCollection).where(
        DocumentCollection.id == collection_id, DocumentCollection.user_id == user_id,
    ))
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    return collection


def _shown(collection: DocumentCollection, db: Session) -> CollectionResponse:
    return CollectionResponse(id=collection.id, name=collection.name, document_ids=list(db.scalars(
        select(CollectionDocument.document_id).where(CollectionDocument.collection_id == collection.id)
        .order_by(CollectionDocument.document_id)
    )))


NAME_TAKEN = "You already have a collection with this name"


def _check_name(name: str, user_id: int, db: Session, own_id: int | None = None) -> None:
    """Refuse a name that differs from another collection of this user only in capital letters."""
    # Locked, so two requests at the same time cannot both pass.
    db.execute(select(User.id).where(User.id == user_id).with_for_update(key_share=True))
    others = db.execute(select(DocumentCollection.id, DocumentCollection.name).where(
        DocumentCollection.user_id == user_id,
    ))
    if any(row.id != own_id and row.name.casefold() == name.casefold() for row in others):
        raise HTTPException(status_code=409, detail=NAME_TAKEN)


def _save(collection: DocumentCollection, db: Session) -> CollectionResponse:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail=NAME_TAKEN) from error
    db.refresh(collection)
    return _shown(collection, db)


@router.get("/collections", response_model=list[CollectionResponse])
def list_collections(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    rows = db.scalars(select(DocumentCollection).where(
        DocumentCollection.user_id == current_user.id,
    ).order_by(DocumentCollection.name, DocumentCollection.id)).all()
    return [_shown(row, db) for row in rows]


@router.post("/collections", response_model=CollectionResponse, status_code=status.HTTP_201_CREATED)
def create_collection(
    payload: CollectionName, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    _check_name(payload.name, current_user.id, db)
    collection = DocumentCollection(user_id=current_user.id, name=payload.name)
    db.add(collection)
    return _save(collection, db)


@router.patch("/collections/{collection_id}", response_model=CollectionResponse)
def rename_collection(
    collection_id: int, payload: CollectionName,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    collection = _owned_collection(collection_id, current_user.id, db)
    _check_name(payload.name, current_user.id, db, collection.id)
    collection.name = payload.name
    return _save(collection, db)


@router.delete("/collections/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collection(
    collection_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """Delete the collection only. Its documents stay."""
    db.delete(_owned_collection(collection_id, current_user.id, db))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/collections/{collection_id}/documents/{document_id}", response_model=CollectionResponse)
def add_to_collection(
    collection_id: int, document_id: int,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    collection = _owned_collection(collection_id, current_user.id, db)
    document = get_owned_document(document_id, current_user.id, db)
    db.execute(insert(CollectionDocument).values(
        collection_id=collection.id, document_id=document.id,
    ).on_conflict_do_nothing())
    db.commit()
    return _shown(collection, db)


@router.delete("/collections/{collection_id}/documents/{document_id}", response_model=CollectionResponse)
def remove_from_collection(
    collection_id: int, document_id: int,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    collection = _owned_collection(collection_id, current_user.id, db)
    db.execute(delete(CollectionDocument).where(
        CollectionDocument.collection_id == collection.id, CollectionDocument.document_id == document_id,
    ))
    db.commit()
    return _shown(collection, db)


# Saved answers


@router.get("/answers", response_model=list[SavedAnswerResponse])
def list_answers(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    return list(db.scalars(select(SavedAnswer).where(
        SavedAnswer.user_id == current_user.id,
    ).order_by(SavedAnswer.id.desc()).limit(100)).all())


@router.post("/answers", response_model=SavedAnswerResponse, status_code=status.HTTP_201_CREATED)
def save_answer(
    payload: SavedAnswerCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user),
):
    """Keep an answer. Its sources are found again here, so a changed quote cannot be saved."""
    points = []
    for point in payload.points:
        document = get_owned_document(point.document_id, current_user.id, db)
        passages = document_passages(db, current_user.id, document.id)
        # The same words can be on several pages, so the page that was shown is tried first.
        passages.sort(key=lambda item: item.page_number != point.page_number)
        offered = [Point.model_construct(statement=point.statement, passage=1, quote=point.quote)]
        kept = next(filter(None, (
            checked_points(offered, [passage], payload.question, {document.id: document.extracted_text})
            for passage in passages
        )), None)
        if kept is None:
            raise HTTPException(status_code=422, detail="A quote in this answer is not in your document")
        points += kept
    answer = SavedAnswer(user_id=current_user.id, question=payload.question, points=points)
    db.add(answer)
    db.commit()
    db.refresh(answer)
    return answer


@router.delete("/answers/{answer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_answer(answer_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    deleted = db.execute(delete(SavedAnswer).where(SavedAnswer.id == answer_id, SavedAnswer.user_id == current_user.id))
    if deleted.rowcount == 0:
        raise HTTPException(status_code=404, detail="Saved answer not found")
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
