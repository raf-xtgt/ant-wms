import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_product_schema import ProductCreate, ProductUpdate, ProductResponse
from app.services.app_nwms_product_service import ProductService, DuplicateProductError

router = APIRouter(prefix="/products", tags=["products"])


@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(payload: ProductCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new product/SKU for the current tenant."""
    service = ProductService(db)
    try:
        product = await service.create(payload, tenant_guid)
        return product
    except DuplicateProductError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[ProductResponse])
async def list_products(
    db: DbDep,
    tenant_guid: TenantDep,
    category: str | None = Query(default=None),
    classification: str | None = Query(
        default=None,
        pattern="^(stable-demand|trending-up|declining-demand)$",
        description="Filter on the Market Trend Analyst's demand classification",
    ),
    search: str | None = Query(default=None, description="Case-insensitive match on SKU or name"),
    sort: str = Query(
        default="created_date",
        pattern="^(created_date|last_analysis_date)$",
        description="Field to order results by, newest first",
    ),
    analyzed_only: bool = Query(
        default=False,
        description="Exclude products the Market Trend Analyst has never classified",
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists products for the current tenant, optionally filtered by category, demand
    classification, and/or search term."""
    service = ProductService(db)
    products, _ = await service.list_products(
        tenant_guid,
        category=category,
        classification=classification,
        search=search,
        skip=skip,
        limit=limit,
        sort=sort,
        analyzed_only=analyzed_only,
    )
    return products


# Declared above /{product_guid} so the literal "top-selling" segment isn't
# swallowed by the path parameter.
@router.get("/top-selling", response_model=ProductResponse)
async def get_top_selling_product(db: DbDep, tenant_guid: TenantDep):
    """Returns the product with the highest all-time shipped volume.

    Backs the audit-trail bar's default focus SKU, so it has something real to
    point at without the caller having to guess one.
    """
    service = ProductService(db)
    product = await service.get_top_selling(tenant_guid)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No shipped orders yet"
        )
    return product


@router.get("/{product_guid}", response_model=ProductResponse)
async def get_product(product_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single product by GUID."""
    service = ProductService(db)
    product = await service.get_by_guid(product_guid, tenant_guid)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product


@router.patch("/{product_guid}", response_model=ProductResponse)
async def update_product(product_guid: uuid.UUID, payload: ProductUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a product's mutable fields."""
    service = ProductService(db)
    product = await service.update(product_guid, tenant_guid, payload)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product


@router.delete("/{product_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a product."""
    service = ProductService(db)
    deleted = await service.delete(product_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
