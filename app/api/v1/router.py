"""Version 1 route composition."""

from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.dataset_items import router as dataset_items_router
from app.api.v1.dataset_transfer import router as dataset_transfer_router
from app.api.v1.datasets import router as datasets_router
from app.api.v1.evaluations import router as evaluations_router
from app.api.v1.experiment_runs import router as experiment_runs_router
from app.api.v1.experiments import router as experiments_router
from app.api.v1.memberships import router as memberships_router
from app.api.v1.overview import router as overview_router
from app.api.v1.provider_configurations import router as provider_configurations_router
from app.api.v1.tenants import router as tenants_router
from app.api.v1.users import router as users_router
from app.api.v1.web_auth import router as web_auth_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(tenants_router)
router.include_router(datasets_router)
router.include_router(experiments_router)
router.include_router(experiment_runs_router)
router.include_router(dataset_items_router)
router.include_router(dataset_transfer_router)
router.include_router(provider_configurations_router)
router.include_router(memberships_router)
router.include_router(users_router)
router.include_router(web_auth_router)
router.include_router(evaluations_router)
router.include_router(overview_router)
