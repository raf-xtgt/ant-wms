import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.schemas.app_nwms_data_import_job_schema import DataImportJobCreate, DataImportJobUpdate


class DataImportJobService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> DataImportJob | None:
        result = await self.db.execute(
            select(DataImportJob).where(
                DataImportJob.guid == guid, DataImportJob.tenant_guid == tenant_guid
            )
        )
        return result.scalar_one_or_none()

    async def list_jobs(
        self, tenant_guid: uuid.UUID, status: str | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[DataImportJob], int]:
        query = select(DataImportJob).where(DataImportJob.tenant_guid == tenant_guid)
        count_query = select(func.count(DataImportJob.guid)).where(DataImportJob.tenant_guid == tenant_guid)

        if status:
            query = query.where(DataImportJob.status == status)
            count_query = count_query.where(DataImportJob.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(DataImportJob.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: DataImportJobCreate, tenant_guid: uuid.UUID) -> DataImportJob:
        job = DataImportJob(
            tenant_guid=tenant_guid,
            uploaded_by=payload.uploaded_by,
            filename=payload.filename,
            raw_dataset_urn=payload.raw_dataset_urn,
            status="uploaded",
        )
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: DataImportJobUpdate) -> DataImportJob | None:
        job = await self.get_by_guid(guid, tenant_guid)
        if job is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(job, field, value)

        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        job = await self.get_by_guid(guid, tenant_guid)
        if job is None:
            return False
        await self.db.delete(job)
        await self.db.commit()
        return True
