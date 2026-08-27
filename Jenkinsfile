pipeline {
    agent any

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timeout(time: 30, unit: 'MINUTES')
        timestamps()
        buildDiscarder(
            logRotator(
                numToKeepStr: '20'
            )
        )
    }

    environment {
        APP_NAME = 'tuteclass-ai-services'
    }

    stages {
        stage('Checkout') {
            steps {
                deleteDir()

                script {
                    def scmVars = checkout scm

                    env.CURRENT_BRANCH = (
                        scmVars.GIT_BRANCH ?: 'unknown'
                    ).replaceFirst('^origin/', '')

                    env.GIT_COMMIT_SHORT = sh(
                        script: 'git rev-parse --short=12 HEAD',
                        returnStdout: true
                    ).trim()

                    env.TEST_IMAGE = "${env.APP_NAME}-test:${env.GIT_COMMIT_SHORT}"
                    env.API_IMAGE = "${env.APP_NAME}-api:${env.GIT_COMMIT_SHORT}"
                    env.WORKER_IMAGE = "${env.APP_NAME}-worker:${env.GIT_COMMIT_SHORT}"
                }

                echo "Branch : ${env.CURRENT_BRANCH}"
                echo "Commit : ${env.GIT_COMMIT_SHORT}"
            }
        }

        stage('Preflight') {
            steps {
                sh '''
                    set -eu

                    echo "======================================"
                    echo "Environment Check"
                    echo "======================================"

                    whoami
                    git --version
                    docker --version
                    docker info > /dev/null

                    echo "Docker Engine accessible."
                '''
            }
        }

        stage('Build CI Image') {
            steps {
                sh '''
                    set -eu

                    docker build \
                        --file Dockerfile.api \
                        --target ci \
                        --tag "${TEST_IMAGE}" \
                        .
                '''
            }
        }

        stage('Quality Gates') {
            steps {
                sh '''
                    set -eu

                    rm -rf test-results
                    mkdir -p test-results
                    TEST_CONTAINER="${APP_NAME}-test-${GIT_COMMIT_SHORT}"
                    docker rm -f "${TEST_CONTAINER}" 2>/dev/null || true

                    docker create \
                        --name "${TEST_CONTAINER}" \
                        "${TEST_IMAGE}" \
                        sh -c '
                            mkdir -p test-results &&
                            python -m ruff check app tests &&
                            python -m black --check app tests &&
                            python -m pytest \
                                tests/unit \
                                --junitxml=test-results/ai-services-tests.xml
                        '

                    set +e
                    docker start -a "${TEST_CONTAINER}"
                    TEST_EXIT_CODE="$?"
                    docker cp "${TEST_CONTAINER}:/app/test-results/." test-results/ \
                        2>/dev/null || true
                    docker rm -f "${TEST_CONTAINER}"
                    exit "${TEST_EXIT_CODE}"
                '''
            }

            post {
                always {
                    junit(
                        testResults: 'test-results/*.xml',
                        allowEmptyResults: true,
                        keepLongStdio: true
                    )
                }
            }
        }

        stage('Build Images') {
            steps {
                sh '''
                    set -eu

                    docker build \
                        --file Dockerfile.api \
                        --target final \
                        --tag "${API_IMAGE}" \
                        .

                    docker build \
                        --file Dockerfile.worker \
                        --tag "${WORKER_IMAGE}" \
                        .

                    echo "API image    : ${API_IMAGE}"
                    echo "Worker image : ${WORKER_IMAGE}"
                '''
            }
        }
    }

    post {
        success {
            echo "======================================"
            echo "AI SERVICES CI SUCCESS"
            echo "======================================"
            echo "Branch       : ${env.CURRENT_BRANCH}"
            echo "Commit       : ${env.GIT_COMMIT_SHORT}"
            echo "API image    : ${env.API_IMAGE}"
            echo "Worker image : ${env.WORKER_IMAGE}"
        }

        failure {
            echo "======================================"
            echo "AI SERVICES CI FAILED"
            echo "======================================"
            echo "Check the failed stage and Test Results."
        }

        always {
            sh '''
                set +e

                echo "Cleaning temporary Docker images..."

                if [ -n "${TEST_IMAGE:-}" ]; then
                    docker image rm "${TEST_IMAGE}" 2>/dev/null || true
                fi

                if [ -n "${APP_NAME:-}" ] && [ -n "${GIT_COMMIT_SHORT:-}" ]; then
                    docker rm -f "${APP_NAME}-test-${GIT_COMMIT_SHORT}" \
                        2>/dev/null || true
                fi

                if [ -n "${API_IMAGE:-}" ]; then
                    docker image rm "${API_IMAGE}" 2>/dev/null || true
                fi

                if [ -n "${WORKER_IMAGE:-}" ]; then
                    docker image rm "${WORKER_IMAGE}" 2>/dev/null || true
                fi
            '''
        }
    }
}
